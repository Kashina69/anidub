"""
Step 4: Generate dub audio from subtitles.

This module converts English subtitles to speech audio files, timed to match 
subtitle durations. Uses Edge TTS for high-quality neural voice synthesis.

Features:
- Parallel TTS processing (batches of 10) for faster generation
- Checkpoint system for resume support (saves every 10 segments)
- Progress tracking with percentage display
- Silence handling for gaps between dialogue

Functions:
- generate_tts_audio(): Generate TTS for single text
- generate_tts_parallel(): Generate TTS for multiple texts in parallel
- generate_dub_with_silence(): Main function - creates timed audio with silence
- batch_generate_dub(): Process multiple subtitle files

Usage:
    result = generate_dub_with_silence("subtitles.srt", "output.mp3")
"""
import re
import subprocess
import json
import time
import logging
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from logger_utils import get_logger


# Try to import audio libraries - will use fallback if not available
try:
    import pydub
    from pydub import AudioSegment
    PYDUB_AVAILABLE = True
except ImportError:
    PYDUB_AVAILABLE = False
    print("Warning: pydub not installed. Install with: pip install pydub")

try:
    import edge_tts
    EDGE_TTS_AVAILABLE = True
except ImportError:
    EDGE_TTS_AVAILABLE = False
    print("Warning: edge-tts not installed. Install with: pip install edge-tts")

# For parallel TTS processing
try:
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    PARALLEL_TTS_AVAILABLE = True
except ImportError:
    PARALLEL_TTS_AVAILABLE = False


class SubtitleEntry:
    """Represents a single subtitle entry with timing and text."""
    
    def __init__(self, index: int, start_time: float, end_time: float, text: str):
        self.index = index
        self.start_time = start_time  # in seconds
        self.end_time = end_time      # in seconds
        self.text = text.strip()
        self.duration = end_time - start_time
    
    def __repr__(self):
        return f"SubtitleEntry({self.index}, {self.start_time:.2f}-{self.end_time:.2f}s, '{self.text[:50]}...')"


def parse_srt_time(time_str: str) -> float:
    """
    Parse SRT time format (HH:MM:SS,mmm) to seconds.
    
    Args:
        time_str: Time string in SRT format (e.g., "00:01:23,456")
    
    Returns:
        Time in seconds as float.
    """
    # Handle comma or dot as millisecond separator
    time_str = time_str.replace(',', '.')
    
    parts = time_str.split(':')
    
    if len(parts) == 3:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
        return hours * 3600 + minutes * 60 + seconds
    elif len(parts) == 2:
        minutes = int(parts[0])
        seconds = float(parts[1])
        return minutes * 60 + seconds
    
    return 0.0


def parse_srt_file(srt_path: str) -> List[SubtitleEntry]:
    """
    Parse an SRT subtitle file.
    
    What: Reads an SRT file and extracts all subtitle entries with
    their timing information (start time, end time, text).
    
    Why: We need to convert subtitle text to speech, and we need
    to know when each subtitle should appear to time the audio correctly.
    
    How it works:
    1. Read the SRT file as text
    2. Split by double newlines to get each subtitle block
    3. For each block: extract index, timing, and text
    4. Convert timing from SRT format (HH:MM:SS,mmm) to seconds
    5. Remove HTML tags from text (common in subtitles)
    6. Return list of SubtitleEntry objects
    
    Args:
        srt_path: Path to the SRT subtitle file.
    
    Returns:
        List of SubtitleEntry objects with timing and text.
    """
    logger = get_logger("AniDub-Step4")
    logger.debug(f"Parsing SRT file: {srt_path}")
    
    path = Path(srt_path)
    
    if not path.exists():
        logger.error(f"SRT file not found: {srt_path}")
        raise FileNotFoundError(f"SRT file not found: {srt_path}")
    
    entries = []
    
    try:
        with open(path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Split by double newlines to get each subtitle block
        blocks = re.split(r'\n\s*\n', content)
        
        for block in blocks:
            lines = block.strip().split('\n')
            
            if len(lines) < 3:
                continue
            
            try:
                # First line is the index
                index = int(lines[0].strip())
                
                # Second line is the timing
                timing_line = lines[1]
                times = timing_line.split(' --> ')
                
                if len(times) != 2:
                    logger.warning(f"Invalid timing format: {timing_line}")
                    continue
                
                start_time = parse_srt_time(times[0].strip())
                end_time = parse_srt_time(times[1].strip())
                
                # Remaining lines are the text
                text = ' '.join(lines[2:])
                
                # Clean up text
                text = re.sub(r'<[^>]+>', '', text)  # Remove HTML tags
                text = text.strip()
                
                if text:  # Only add non-empty subtitles
                    entry = SubtitleEntry(index, start_time, end_time, text)
                    entries.append(entry)
                    
            except (ValueError, IndexError) as e:
                logger.warning(f"Failed to parse subtitle block: {e}")
                continue
        
        logger.info(f"Parsed {len(entries)} subtitle entries from {path.name}")
        
    except Exception as e:
        logger.error(f"Error reading SRT file: {e}")
        raise
    
    return entries


def generate_tts_audio(text: str, output_path: str, voice: str = "en-US-AriaNeural") -> bool:
    """
    Generate TTS audio for a single text segment.
    
    Uses Edge TTS (free, high quality) to generate speech audio.
    
    Args:
        text: Text to convert to speech.
        output_path: Path for output audio file.
        voice: TTS voice to use.
    
    Returns:
        True if successful, False otherwise.
    """
    logger = get_logger("AniDub-Step4")
    logger.debug(f"Generating TTS for: '{text[:50]}...'")
    
    if not EDGE_TTS_AVAILABLE:
        logger.error("edge-tts not installed. Cannot generate speech.")
        return False
    
    try:
        import asyncio
        
        async def generate():
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(output_path)
        
        asyncio.run(generate())
        logger.debug(f"TTS audio saved to: {output_path}")
        return True
        
    except Exception as e:
        logger.error(f"TTS generation failed: {e}")
        return False


def generate_tts_parallel(texts: List[str], output_paths: List[str], voice: str = "en-US-AriaNeural", max_workers: int = 5) -> List[bool]:
    """
    Generate TTS audio for multiple text segments in parallel.
    
    Uses asyncio with ThreadPoolExecutor for concurrent TTS generation.
    
    Args:
        texts: List of texts to convert to speech.
        output_paths: List of output paths for each audio file.
        voice: TTS voice to use.
        max_workers: Maximum number of parallel tasks.
    
    Returns:
        List of success status for each text.
    """
    if not PARALLEL_TTS_AVAILABLE or not EDGE_TTS_AVAILABLE:
        # Fall back to sequential
        return [generate_tts_audio(t, p, voice) for t, p in zip(texts, output_paths)]
    
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    
    async def generate_single(text: str, output_path: str) -> bool:
        try:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(output_path)
            return True
        except Exception:
            return False
    
    async def generate_all():
        tasks = [generate_single(t, p) for t, p in zip(texts, output_paths)]
        return await asyncio.gather(*tasks)
    
    # Run in thread pool to avoid blocking
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        results = loop.run_until_complete(generate_all())
        return list(results)
    finally:
        loop.close()


def get_audio_duration(audio_path: str) -> float:
    """
    Get the duration of an audio file in seconds.
    
    Args:
        audio_path: Path to the audio file.
    
    Returns:
        Duration in seconds.
    """
    if not PYDUB_AVAILABLE:
        return 0.0
    
    try:
        audio = AudioSegment.from_file(audio_path)
        return len(audio) / 1000.0  # Convert ms to seconds
    except Exception:
        return 0.0


def adjust_audio_speed(audio_path: str, target_duration: float) -> str:
    """
    Adjust audio playback speed to match target duration.
    
    If generated speech is shorter/longer than subtitle duration,
    adjust speed to fit the time window.
    
    Args:
        audio_path: Path to the audio file.
        target_duration: Target duration in seconds.
    
    Returns:
        Path to the adjusted audio file (may be the same file if no adjustment needed).
    """
    if not PYDUB_AVAILABLE:
        return audio_path
    
    current_duration = get_audio_duration(audio_path)
    
    if current_duration <= 0:
        return audio_path
    
    # If audio is close to target, no adjustment needed
    if abs(current_duration - target_duration) < 0.1:
        return audio_path
    
    # Calculate speed adjustment
    speed_ratio = current_duration / target_duration
    
    # Limit speed adjustment to reasonable range (0.5x to 2x)
    speed_ratio = max(0.5, min(2.0, speed_ratio))
    
    try:
        audio = AudioSegment.from_file(audio_path)
        
        # Adjust speed using set_frame_rate
        new_frame_rate = int(audio.frame_rate * speed_ratio)
        audio = audio._set_frame_rate(new_frame_rate)
        
        # Save adjusted audio
        adjusted_path = audio_path.replace('.mp3', '_adjusted.mp3')
        audio.export(adjusted_path, format='mp3')
        
        return adjusted_path
        
    except Exception as e:
        logger = get_logger("AniDub-Step4")
        logger.warning(f"Could not adjust audio speed: {e}")
        return audio_path


def generate_dub_audio(subtitle_path: str, output_path: str, voice: str = "en-US-AriaNeural") -> bool:
    """
    Generate a complete dub audio file from subtitles.
    
    Main function that converts subtitle text to timed audio segments
    and combines them into a single audio file.
    
    Args:
        subtitle_path: Path to the SRT subtitle file.
        output_path: Path for the output audio file.
        voice: TTS voice name to use.
    
    Returns:
        True if successful, False otherwise.
    
    Flow:
        1. Parse the SRT file to get subtitle entries
        2. For each entry, generate TTS audio
        3. Adjust audio timing to match subtitle duration
        4. Add silence between dialogue segments
        5. Combine all segments into a single audio file
    """
    logger = get_logger("AniDub-Step4")
    logger.step("GENERATE_DUB_AUDIO", f"Processing: {subtitle_path}")
    
    if not PYDUB_AVAILABLE:
        logger.error("pydub required for audio processing")
        return False
    
    if not EDGE_TTS_AVAILABLE:
        logger.error("edge-tts required for speech generation")
        return False
    
    # Step 4.1: Parse subtitles
    logger.debug("Step 4.1: Parsing subtitle file")
    try:
        entries = parse_srt_file(subtitle_path)
    except Exception as e:
        logger.error(f"Failed to parse subtitles: {e}")
        return False
    
    if not entries:
        logger.error("No subtitle entries found")
        return False
    
    # Step 4.2: Generate TTS for each entry
    logger.debug("Step 4.2: Generating TTS audio for each subtitle")
    
    temp_dir = Path(output_path).parent / "temp_tts"
    temp_dir.mkdir(parents=True, exist_ok=True)
    
    audio_segments = []
    
    for idx, entry in enumerate(entries):
        logger.debug(f"Processing subtitle {idx + 1}/{len(entries)}: {entry.text[:30]}...")
        
        # Skip very short or empty entries
        if len(entry.text) < 2:
            continue
        
        # Generate TTS audio for this subtitle
        temp_audio = temp_dir / f"segment_{idx}.mp3"
        
        success = generate_tts_audio(entry.text, str(temp_audio), voice)
        
        if not success or not temp_audio.exists():
            logger.warning(f"Failed to generate TTS for entry {idx}")
            continue
        
        # Step 4.3: Adjust audio to match subtitle duration
        logger.debug(f"  Adjusting audio to fit {entry.duration:.2f}s")
        adjusted_audio = adjust_audio_speed(str(temp_audio), entry.duration)
        
        try:
            segment = AudioSegment.from_file(adjusted_audio)
            audio_segments.append(segment)
        except Exception as e:
            logger.warning(f"Could not load audio segment: {e}")
    
    # Step 4.4: Combine all segments with proper timing
    logger.debug("Step 4.4: Combining audio segments")
    
    if not audio_segments:
        logger.error("No audio segments generated")
        return False
    
    # Create combined audio
    combined = audio_segments[0]
    
    for i in range(1, len(audio_segments)):
        # Add a small gap between segments (100ms)
        gap = AudioSegment.silent(duration=100)
        combined = combined + gap + audio_segments[i]
    
    # Step 4.5: Export the final audio
    logger.debug("Step 4.5: Exporting final audio")
    
    try:
        combined.export(output_path, format='mp3')
        logger.info(f"Dub audio generated: {output_path}")
        
        # Cleanup temp files
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)
        
        return True
        
    except Exception as e:
        logger.error(f"Failed to export audio: {e}")
        return False


def generate_dub_with_silence(subtitle_path: str, output_path: str, total_duration: float = None, voice: str = "en-US-AriaNeural") -> bool:
    """
    Generate dub audio with proper silence gaps matching original timing.
    
    What: Converts subtitles to speech audio while preserving gaps between
    dialogue where there was no speech in the original.
    
    Why: Simply concatenating TTS audio would lose the timing structure.
    We need silence in the gaps where there's no dialogue so the output
    matches the original video length and timing.
    
    How it works:
    1. Parse SRT to get subtitle entries with timing
    2. Create a silent audio track matching total video duration
    3. Generate TTS audio for each subtitle (in parallel batches)
    4. Place speech at correct positions in the silent track
    5. Handle cases where speech is longer than subtitle duration (trim)
    6. Save checkpoint after each batch for resume support
    7. Export final combined audio
    
    Key features:
    - Parallel TTS: Processes 10 subtitles at a time for speed
    - Checkpoint: Saves progress every batch for resume capability
    - Timing: Preserves gaps between dialogue as silence
    
    Args:
        subtitle_path: Path to SRT file.
        output_path: Path for output audio.
        total_duration: Total duration in seconds. If None, uses last subtitle end time.
        voice: TTS voice to use.
    
    Returns:
        True if successful.
    """
    logger = get_logger("AniDub-Step4")
    logger.step("GENERATE_DUB_WITH_SILENCE", f"Processing: {subtitle_path}")
    
    if not PYDUB_AVAILABLE or not EDGE_TTS_AVAILABLE:
        logger.error("Required libraries not available")
        return False
    
    # Parse subtitles
    entries = parse_srt_file(subtitle_path)
    
    if not entries:
        logger.error("No subtitle entries found")
        return False
    
    # Determine total duration
    if total_duration is None:
        total_duration = entries[-1].end_time + 5  # Add 5 second buffer
    
    logger.debug(f"Total duration: {total_duration}s")
    
    # Create temp directory
    temp_dir = Path(output_path).parent / "temp_tts"
    temp_dir.mkdir(parents=True, exist_ok=True)
    
    # Create a silent base audio
    total_ms = int(total_duration * 1000)
    combined = AudioSegment.silent(duration=total_ms)
    
    # Load checkpoint if exists (resume support)
    checkpoint_file = Path(output_path).parent / ".tts_checkpoint.json"
    completed_segments = set()
    if checkpoint_file.exists():
        try:
            import json
            with open(checkpoint_file, 'r') as f:
                data = json.load(f)
                completed_segments = set(data.get('completed', []))
                logger.info(f"Resuming from checkpoint: {len(completed_segments)} segments already done")
        except:
            pass
    
    # Process each entry
    total_entries = len(entries)
    last_status_time = time.time()
    
    # Use batch parallel TTS processing for better performance
    batch_size = 10  # Process 10 subtitles at a time
    
    pending_entries = [(idx, entry) for idx, entry in enumerate(entries) 
                       if idx not in completed_segments and len(entry.text) >= 2]
    
    # Process in batches
    for batch_start in range(0, len(pending_entries), batch_size):
        batch = pending_entries[batch_start:batch_start + batch_size]
        
        if not batch:
            continue
        
        # Prepare batch data - batch is list of (idx, entry) tuples
        batch_texts = [entry.text for idx, entry in batch]
        batch_indices = [idx for idx, entry in batch]
        batch_outputs = [str(temp_dir / f"segment_{idx}.mp3") for idx in batch_indices]
        
        # Generate TTS in parallel for this batch
        results = generate_tts_parallel(batch_texts, batch_outputs, voice)
        
        # Process results
        for (idx, entry), temp_audio_path, success in zip(batch, batch_outputs, results):
            if not success:
                continue
            
            try:
                speech = AudioSegment.from_file(temp_audio_path)
                
                # Calculate position and duration
                start_ms = int(entry.start_time * 1000)
                target_duration = int(entry.duration * 1000)
                speech_duration = len(speech)
                
                # If speech is longer than subtitle duration, trim it
                if speech_duration > target_duration:
                    speech = speech[:target_duration]
                
                # Replace silence at that position with speech
                before = combined[:start_ms]
                after = combined[start_ms + len(speech):] if start_ms + len(speech) < len(combined) else AudioSegment.empty()
                
                combined = before + speech + after
                
                # Mark as completed
                completed_segments.add(idx)
                
            except Exception as e:
                logger.warning(f"Error processing entry {idx}: {e}")
        
        # Save checkpoint after each batch
        try:
            import json
            with open(checkpoint_file, 'w') as f:
                json.dump({
                    'completed': list(completed_segments),
                    'total': total_entries,
                    'subtitle': str(subtitle_path)
                }, f)
        except:
            pass
        
        # Progress update
        current_time = time.time()
        progress = len(completed_segments) / total_entries * 100
        logger.info(f"  TTS Progress: {len(completed_segments)}/{total_entries} ({progress:.1f}%)")
    
    # Export
    try:
        combined.export(output_path, format='mp3')
        logger.info(f"Dub audio with silence generated: {output_path}")
        
        # Cleanup
        import shutil
        shutil.rmtree(temp_dir, ignore_errors=True)
        
        return True
        
    except Exception as e:
        logger.error(f"Failed to export: {e}")
        return False


def batch_generate_dub(subtitle_paths: List[str], output_dir: str, voice: str = "en-US-AriaNeural") -> Dict[str, bool]:
    """
    Generate dub audio for multiple subtitle files.
    
    Args:
        subtitle_paths: List of paths to SRT subtitle files.
        output_dir: Directory for output audio files.
        voice: TTS voice to use.
    
    Returns:
        Dictionary mapping subtitle path to success status.
    """
    logger = get_logger("AniDub-Step4")
    logger.step("BATCH_GENERATE_DUB", f"Processing {len(subtitle_paths)} subtitle file(s)")
    
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    results = {}
    
    for idx, sub_path in enumerate(subtitle_paths, 1):
        sub_name = Path(sub_path).stem
        audio_output = output_path / f"{sub_name}_dub.mp3"
        
        logger.info(f"Processing {idx}/{len(subtitle_paths)}: {sub_name}")
        
        success = generate_dub_with_silence(str(sub_path), str(audio_output))
        results[sub_path] = success
        
        if success:
            logger.info(f"  SUCCESS: {audio_output}")
        else:
            logger.warning(f"  FAILED")
    
    success_count = sum(1 for v in results.values() if v)
    logger.info(f"Batch complete: {success_count}/{len(subtitle_paths)} successful")
    
    return results


if __name__ == "__main__":
    # Test the module
    import sys
    
    if len(sys.argv) > 1:
        test_srt = sys.argv[1]
    else:
        test_srt = None
    
    logger = get_logger("AniDub-Test")
    
    if test_srt:
        logger.info(f"Testing generate_dub with: {test_srt}")
        
        output = test_srt.replace('.srt', '_dub.mp3')
        
        try:
            success = generate_dub_with_silence(test_srt, output)
            if success:
                print(f"\nGenerated: {output}")
            else:
                print("\nFailed to generate dub audio")
        except Exception as e:
            logger.error(f"Error: {e}")
    else:
        print("Usage: python step4_generate_dub.py <subtitle.srt>")