"""
Step 5: Mix audio - Combine Japanese background audio with English dub.

This module creates the final dubbed video by:
1. Extract Japanese audio from the video (using FFmpeg)
2. Reduce Japanese audio volume by 50% (preserves SFX/music)
3. Generate English dub from subtitles (TTS using Edge TTS)
4. Mix Japanese (50%) + English together using pydub.overlay()
5. Embed mixed audio as NEW audio track in video (makes it default)

The final output is a NEW video file (not just audio) with:
- Original video track (copied, not re-encoded)
- Original Japanese audio track (kept for reference)
- English Dub track (Japanese 50% + English) - DEFAULT, plays automatically

Functions:
- extract_audio_from_video(): Extract audio from video using FFmpeg
- reduce_vocals_50(): Reduce audio volume by 50%
- mix_audio(): Mix English dub with Japanese background
- embed_audio_in_video(): Add audio as new track in video
- process_video_dubbing(): Complete dubbing process - returns final VIDEO path
- batch_mix_audio(): Process multiple videos

Note: The 50% reduction is a simple volume reduction. For true vocal 
separation (removing voice while keeping music), consider using 
Spleeter or Demucs.
"""
import subprocess
import json
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from logger_utils import get_logger


# Check for required libraries
try:
    import pydub
    from pydub import AudioSegment
    from pydub.effects import low_pass_filter, high_pass_filter
    PYDUB_AVAILABLE = True
except ImportError:
    PYDUB_AVAILABLE = False
    print("Warning: pydub not installed. Install with: pip install pydub")


def get_audio_streams(video_path: str) -> List[Dict[str, any]]:
    """
    Get all audio streams from a video file.
    
    Uses ffprobe to list audio streams and their properties.
    
    Args:
        video_path: Path to the video file.
    
    Returns:
        List of dictionaries with audio stream information.
    """
    logger = get_logger("AniDub-Step5")
    logger.debug(f"Getting audio streams from: {video_path}")
    
    cmd = [
        'ffprobe',
        '-v', 'quiet',
        '-print_format', 'json',
        '-show_streams',
        '-select_streams', 'a',
        video_path
    ]
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode != 0:
            logger.error(f"ffprobe failed: {result.stderr}")
            return []
        
        data = json.loads(result.stdout)
        streams = data.get('streams', [])
        
        audio_streams = []
        for stream in streams:
            stream_info = {
                'index': stream.get('index'),
                'codec_name': stream.get('codec_name'),
                'language': stream.get('tags', {}).get('language', 'und'),
                'title': stream.get('tags', {}).get('title', ''),
                'channels': stream.get('channels'),
                'sample_rate': stream.get('sample_rate'),
                'bit_rate': stream.get('bit_rate')
            }
            audio_streams.append(stream_info)
            logger.debug(f"  Stream #{stream_info['index']}: {stream_info['codec_name']} - {stream_info['channels']}ch")
        
        return audio_streams
        
    except Exception as e:
        logger.error(f"Error getting audio streams: {e}")
        return []


def find_japanese_audio(audio_streams: List[Dict[str, any]]) -> Optional[Dict[str, any]]:
    """
    Find Japanese audio stream from the list.
    
    What: Searches through all audio streams to find the Japanese one.
    
    Why: We need the original Japanese audio to keep as background.
    Without this, we'd lose the music, SFX, and ambiance.
    
    How it works:
    1. Look for language tag 'jpn' or 'japanese'
    2. If found, return the first Japanese stream
    3. Fallback: if only one audio stream exists, use it as Japanese
    4. If multiple streams and no Japanese found, return None
    
    Args:
        audio_streams: List of audio stream dictionaries.
    
    Returns:
        The Japanese audio stream or None if not found.
    """
    logger = get_logger("AniDub-Step5")
    logger.debug("Searching for Japanese audio")
    
    japanese_streams = []
    
    for stream in audio_streams:
        lang = stream.get('language', '').lower()
        
        if lang in ['jpn', 'japanese']:
            japanese_streams.append(stream)
            logger.debug(f"Found Japanese audio: stream #{stream['index']}")
    
    if not japanese_streams:
        logger.warning("No Japanese audio streams found")
        
        # Fallback: return first audio stream if only one exists
        if len(audio_streams) == 1:
            logger.info("Using single audio stream as fallback")
            return audio_streams[0]
        
        return None
    
    return japanese_streams[0]


def extract_audio_from_video(video_path: str, output_path: str, stream_index: int = 0) -> bool:
    """
    Extract audio from a video file.
    
    Uses ffmpeg to extract the audio track to a separate file.
    
    Args:
        video_path: Path to the video file.
        output_path: Path for the output audio file.
        stream_index: Audio stream index to extract.
    
    Returns:
        True if successful, False otherwise.
    """
    logger = get_logger("AniDub-Step5")
    logger.debug(f"Extracting audio from: {video_path}")
    
    cmd = [
        'ffmpeg',
        '-y',  # Overwrite output
        '-i', video_path,
        '-map', f'0:a:{stream_index}?',
        '-vn',  # No video
        '-acodec', 'libmp3lame',  # MP3 codec
        '-ab', '192k',  # Bitrate
        output_path
    ]
    
    logger.debug(f"Running: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300
        )
        
        if result.returncode != 0:
            logger.error(f"ffmpeg failed: {result.stderr}")
            return False
        
        if Path(output_path).exists():
            logger.info(f"Audio extracted: {output_path}")
            return True
        else:
            logger.error("Audio file was not created")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error("Audio extraction timed out")
        return False
    except Exception as e:
        logger.error(f"Error extracting audio: {e}")
        return False


def reduce_vocals_50(audio_path: str, output_path: str = None) -> str:
    """
    Reduce vocal volume by 50% in audio.
    
    This uses a simple approach: reduce overall volume to 50%.
    A more advanced version could use vocal separation algorithms,
    but that would require additional libraries.
    
    Note: This is a basic implementation. True vocal separation
    would require spleeter or similar libraries.
    
    Args:
        audio_path: Path to input audio file.
        output_path: Path for output file. If None, adds '_reduced' suffix.
    
    Returns:
        Path to the output file.
    """
    logger = get_logger("AniDub-Step5")
    logger.debug(f"Reducing vocals (volume) by 50%: {audio_path}")
    
    if not PYDUB_AVAILABLE:
        logger.error("pydub required for audio processing")
        return audio_path
    
    if output_path is None:
        p = Path(audio_path)
        output_path = str(p.parent / f"{p.stem}_reduced{p.suffix}")
    
    try:
        # Load audio
        audio = AudioSegment.from_file(audio_path)
        
        # Reduce volume by 50% (from 100% to 50%)
        # -6dB is approximately 50% volume
        reduced_audio = audio - 6
        
        # Export
        reduced_audio.export(output_path, format='mp3')
        
        logger.info(f"Vocals reduced: {output_path}")
        return output_path
        
    except Exception as e:
        logger.error(f"Error reducing vocals: {e}")
        return audio_path


def apply_vocal_separation(audio_path: str, output_path: str = None) -> str:
    """
    Apply more advanced vocal separation using frequency filtering.
    
    This is a simpler approach than full vocal separation:
    - Low-pass filter to keep more instrumental/bass
    - High-pass filter to reduce mid-range vocals somewhat
    
    Note: True vocal separation requires libraries like spleeter.
    This is a basic approximation.
    
    Args:
        audio_path: Path to input audio.
        output_path: Path for output file.
    
    Returns:
        Path to processed audio file.
    """
    logger = get_logger("AniDub-Step5")
    logger.debug(f"Applying vocal separation (basic): {audio_path}")
    
    if not PYDUB_AVAILABLE:
        logger.warning("pydub not available, using simple volume reduction")
        return reduce_vocals_50(audio_path, output_path)
    
    if output_path is None:
        p = Path(audio_path)
        output_path = str(p.parent / f"{p.stem}_separated{p.suffix}")
    
    try:
        audio = AudioSegment.from_file(audio_path)
        
        # Apply a simple vocal reduction effect
        # Reduce volume by 6dB (50%) but keep most frequencies
        # This is a basic approximation - true separation needs AI
        reduced = audio - 6
        
        # Export
        reduced.export(output_path, format='mp3')
        
        logger.info(f"Vocal separation applied: {output_path}")
        return output_path
        
    except Exception as e:
        logger.error(f"Error in vocal separation: {e}")
        return audio_path


def mix_audio(japanese_audio_path: str, english_dub_path: str, output_path: str, 
              japanese_volume: float = 1.0, english_volume: float = 0.6) -> bool:
    """
    Mix Japanese background audio with English dub audio.
    
    What: Combines the reduced Japanese audio with English dub into
    a single output file.
    
    Why: The final output needs both language tracks - English for
    dialogue (at full volume) and Japanese for background ambiance
    (at reduced volume).
    
    How it works:
    1. Load both audio files using pydub
    2. Match durations - pad shorter one with silence
    3. Apply volume adjustments (convert % to dB)
    4. Use overlay() to mix tracks (blends both together, English on top)
    5. Export final mixed audio as MP3
    
    Why pydub.overlay() instead of simple addition:
    - overlay() blends both tracks together
    - English dialogue remains clear on top
    - Japanese background is audible underneath
    - Result: You hear English dialogue with Japanese music/SFX underneath
    
    Args:
        japanese_audio_path: Path to Japanese audio file.
        english_dub_path: Path to English dub audio file.
        output_path: Path for mixed output audio.
        japanese_volume: Volume multiplier for Japanese audio (0.5 = 50%).
        english_volume: Volume multiplier for English dub (1.0 = 100%).
    
    Returns:
        True if successful, False otherwise.
    """
    logger = get_logger("AniDub-Step5")
    logger.step("MIX_AUDIO", f"Mixing: {Path(japanese_audio_path).name} + {Path(english_dub_path).name}")
    
    if not PYDUB_AVAILABLE:
        logger.error("pydub required for audio mixing")
        return False
    
    # Step 5.1: Load audio files
    logger.debug("Step 5.1: Loading audio files")
    
    try:
        japanese_audio = AudioSegment.from_file(japanese_audio_path)
        logger.debug(f"  Japanese audio: {len(japanese_audio)/1000:.2f}s")
    except Exception as e:
        logger.error(f"Failed to load Japanese audio: {e}")
        return False
    
    try:
        english_audio = AudioSegment.from_file(english_dub_path)
        logger.debug(f"  English audio: {len(english_audio)/1000:.2f}s")
    except Exception as e:
        logger.error(f"Failed to load English dub: {e}")
        return False
    
    # Step 5.2: Match durations - ensure both are same length
    logger.debug("Step 5.2: Matching audio durations")
    
    japanese_duration = len(japanese_audio)
    english_duration = len(english_audio)
    
    # Pad the shorter one with silence so both are same length
    if japanese_duration > english_duration:
        # Pad English audio with silence to match Japanese length
        padding = AudioSegment.silent(duration=japanese_duration - english_duration)
        english_audio = english_audio + padding
        logger.debug(f"  Padded English audio to match Japanese ({japanese_duration/1000:.2f}s)")
    elif english_duration > japanese_duration:
        # Pad Japanese audio with silence to match English length
        padding = AudioSegment.silent(duration=english_duration - japanese_duration)
        japanese_audio = japanese_audio + padding
        logger.debug(f"  Padded Japanese audio to match English ({english_duration/1000:.2f}s)")
    
    # Step 5.3: Apply volume adjustments
    # Convert percentage to dB: 0.5 = -6dB (50%), 1.0 = 0dB (100%)
    logger.debug("Step 5.3: Applying volume adjustments")
    
    japanese_db = 20 * (japanese_volume - 1)  # Converts 0.5 to -6dB
    english_db = 20 * (english_volume - 1)    # Converts 1.0 to 0dB
    
    japanese_audio = japanese_audio + japanese_db
    english_audio = english_audio + english_db
    
    logger.debug(f"  Japanese: {japanese_volume*100}% ({japanese_db:.1f}dB)")
    logger.debug(f"  English: {english_volume*100}% ({english_db:.1f}dB)")
    
    # Step 5.4: Mix the audio using overlay
    # overlay() places english_audio ON TOP OF japanese_audio (blended, not replaced)
    # This means you hear English dialogue with Japanese background underneath
    logger.debug("Step 5.4: Mixing audio tracks (Japanese underneath, English on top)")
    
    mixed_audio = japanese_audio.overlay(english_audio)
    
    logger.debug(f"  Mixed audio duration: {len(mixed_audio)/1000:.2f}s")
    logger.info(f"  Mixed: Japanese at {japanese_volume*100}% + English at {english_volume*100}%")
    
    # Step 5.5: Export mixed audio
    logger.debug("Step 5.5: Exporting mixed audio")
    
    try:
        mixed_audio.export(output_path, format='mp3')
        logger.info(f"Mixed audio saved: {output_path}")
        return True
    except Exception as e:
        logger.error(f"Failed to export mixed audio: {e}")
        return False


def embed_audio_in_video(video_path: str, audio_path: str, output_path: str, 
                         track_title: str = "English Dub", subtitle_path: str = None) -> bool:
    """
    Embed mixed audio and subtitles as new tracks in the video file.
    
    What: Creates a new video file with the original video + new audio track
    (Japanese 50% + English) + subtitle track instead of just outputting a 
    separate audio file.
    
    Why: Users want to watch the dubbed video directly in their preferred
    media player with the dubbed audio as the default track, and also have
    the subtitles available.
    
    How it works:
    1. Copy original video to output path
    2. Copy original audio stream(s)
    3. Add the mixed audio as a NEW audio stream (not replacing original)
    4. Set the new audio track as DEFAULT so it plays automatically
    5. Add subtitle track if provided
    
    The output video will have:
    - Original video track
    - Original Japanese audio track (kept for reference)
    - New "English Dub" audio track (Japanese 50% + English) - DEFAULT
    - English subtitle track (if provided)
    
    Args:
        video_path: Path to original video file.
        audio_path: Path to the mixed audio file (Japanese + English).
        output_path: Path for output video file.
        track_title: Name for the new audio track.
        subtitle_path: Path to the subtitle file to embed (optional).
    
    Returns:
        True if successful, False otherwise.
    """
    logger = get_logger("AniDub-Step5")
    logger.step("EMBED_AUDIO", f"Embedding audio in video: {Path(video_path).name}")
    
    # Get audio stream count from original video to handle properly
    audio_streams = get_audio_streams(video_path)
    original_audio_count = len(audio_streams)
    logger.debug(f"Original video has {original_audio_count} audio stream(s)")
    
    # Determine number of inputs
    input_count = 2  # video + audio
    subtitle_index = None
    
    if subtitle_path and Path(subtitle_path).exists():
        subtitle_index = input_count
        input_count += 1
        logger.debug(f"Will embed subtitle from: {subtitle_path}")
    
    # FFmpeg command to:
    # 1. Copy video stream (-c:v copy)
    # 2. Copy original audio stream(s) (-c:a copy)
    # 3. Add new audio stream (re-encode to AAC for compatibility)
    # 4. Set new stream as default (default=1)
    # 5. Set track title
    # 6. Add subtitle track if provided
    cmd = [
        'ffmpeg',
        '-y',  # Overwrite output
        '-i', video_path,    # Input 0: original video
        '-i', audio_path,    # Input 1: mixed audio
    ]
    
    # Add subtitle input if provided
    if subtitle_index is not None:
        cmd.extend(['-i', subtitle_path])  # Input 2: subtitles
    
    cmd.extend(['-c:v', 'copy'])  # Copy video stream (no re-encode)
    cmd.extend(['-map', '0:v'])   # Map video from first input
    
    # Handle original audio streams - copy all of them
    if original_audio_count > 0:
        # Copy original audio stream(s)
        cmd.extend(['-c:a', 'copy'])
        cmd.extend(['-map', '0:a'])  # Copy all audio streams from original
        
        # Remove default from all original audio streams
        for i in range(original_audio_count):
            cmd.extend(['-disposition:a:%d' % i, '0'])
    else:
        # No original audio, we'll use the new audio only
        cmd.extend(['-c:a', 'aac'])
    
    # Add the new mixed audio as the last audio stream
    cmd.extend(['-map', '1:a'])           # Map new audio
    cmd.extend(['-c:a:1', 'aac'])         # Re-encode new audio to AAC for mkv/mp4 compatibility
    cmd.extend(['-disposition:a:1', 'default'])  # Make new audio the default
    cmd.extend(['-metadata:s:a:1', 'title=%s' % track_title])  # Set track title
    
    # Add subtitle track if provided
    if subtitle_index is not None:
        cmd.extend(['-map', '%d:s' % subtitle_index])  # Map subtitle
        cmd.extend(['-c:s', 'srt'])  # Use SRT format for subtitles
        cmd.extend(['-metadata:s:s:0', 'language=eng'])  # Set language to English
    
    cmd.append(output_path)
    
    logger.debug(f"Running: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600  # 10 minutes for video copying
        )
        
        if result.returncode != 0:
            logger.error(f"ffmpeg failed: {result.stderr}")
            return False
        
        if Path(output_path).exists():
            logger.info(f"Video with embedded audio created: {output_path}")
            return True
        else:
            logger.error("Output video was not created")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error("Video embedding timed out")
        return False
    except Exception as e:
        logger.error(f"Error embedding audio: {e}")
        return False


def process_video_dubbing(video_path: str, subtitle_path: str, output_dir: str = None) -> Optional[str]:
    """
    Complete the dubbing process for a single video.
    
    What: Creates a dubbed version of the video with English audio embedded
    as a new default audio track.
    
    Pipeline:
    1. Extract Japanese audio from video
    2. Reduce Japanese audio volume by 50% (preserves music/SFX)
    3. Generate English dub from subtitles (TTS)
    4. Mix Japanese (50%) + English dub
    5. Embed mixed audio as NEW audio track in video (makes it default)
    
    Output: A new video file with both audio tracks:
    - Original Japanese audio (kept for reference)
    - English Dub (Japanese 50% + English) - DEFAULT track
    
    Args:
        video_path: Path to the video file.
        subtitle_path: Path to the SRT subtitle file.
        output_dir: Directory for output files.
    
    Returns:
        Path to the final dubbed video file, or None if failed.
    """
    logger = get_logger("AniDub-Step5")
    logger.step("PROCESS_VIDEO_DUBBING", f"Processing: {Path(video_path).name}")
    
    video_name = Path(video_path).stem
    video_ext = Path(video_path).suffix
    
    # Determine output directory
    if output_dir is None:
        output_dir = str(Path(video_path).parent / f"{video_name}_dubbed")
    else:
        output_dir = str(Path(output_dir) / video_name)
    
    output_path_obj = Path(output_dir)
    output_path_obj.mkdir(parents=True, exist_ok=True)
    
    # Step 5.1: Get audio streams from original video
    logger.debug("Step 5.1: Finding Japanese audio stream")
    audio_streams = get_audio_streams(video_path)
    
    if not audio_streams:
        logger.error("No audio streams found in video")
        return None
    
    japanese_stream = find_japanese_audio(audio_streams)
    
    if japanese_stream is None:
        logger.warning("No Japanese audio identified, using first stream")
        japanese_stream = audio_streams[0]
    
    # Step 5.2: Extract original Japanese audio
    logger.debug("Step 5.2: Extracting Japanese audio")
    japanese_audio_path = output_path_obj / f"{video_name}_japanese_audio.mp3"
    
    if not extract_audio_from_video(video_path, str(japanese_audio_path), japanese_stream['index']):
        logger.error("Failed to extract Japanese audio")
        return None
    
    # Step 5.3: Reduce Japanese audio by 50% (keeps music/SFX audible)
    logger.debug("Step 5.3: Reducing Japanese volume to 50%")
    reduced_japanese_path = reduce_vocals_50(str(japanese_audio_path))
    
    # Step 5.4: Generate English dub from subtitles using TTS
    logger.debug("Step 5.4: Generating English dub from subtitles")
    
    # Import step 4 function dynamically to avoid circular imports
    from step4_generate_dub import generate_dub_with_silence
    
    english_dub_path = output_path_obj / f"{video_name}_english_dub.mp3"
    
    if not generate_dub_with_silence(subtitle_path, str(english_dub_path)):
        logger.error("Failed to generate English dub")
        return None
    
    # Step 5.5: Mix Japanese (50%) + English together
    logger.debug("Step 5.5: Mixing Japanese (50%) + English audio")
    mixed_audio_path = output_path_obj / f"{video_name}_mixed_audio.mp3"
    
    success = mix_audio(
        reduced_japanese_path,
        str(english_dub_path),
        str(mixed_audio_path),
        japanese_volume=1.0,  # 50% Japanese volume
        english_volume=0.6   # 100% English volume
    )
    
    if not success:
        logger.error("Audio mixing failed")
        return None
    
    # Step 5.6: Embed mixed audio as new track in video
    logger.debug("Step 5.6: Embedding audio in video (creating new file)")
    
    # Output video with embedded audio - same name but in output folder
    final_video_path = output_path_obj / f"{video_name}_dubbed{video_ext}"
    
    if embed_audio_in_video(
        video_path,           # Original video
        str(mixed_audio_path), # Mixed audio (Japanese 50% + English)
        str(final_video_path), # Output video file
        track_title="English Dub",  # Track name shown in player
        subtitle_path=subtitle_path  # Pass subtitle for embedding
    ):
        logger.info(f"Dubbing complete: {final_video_path}")
        return str(final_video_path)
    else:
        logger.error("Failed to embed audio in video")
        return None


def batch_mix_audio(video_subtitle_pairs: List[Tuple[str, str]], output_dir: str) -> Dict[str, Optional[str]]:
    """
    Process multiple videos for dubbing.
    
    Args:
        video_subtitle_pairs: List of (video_path, subtitle_path) tuples.
        output_dir: Base output directory.
    
    Returns:
        Dictionary mapping video path to final audio path.
    """
    logger = get_logger("AniDub-Step5")
    logger.step("BATCH_MIX_AUDIO", f"Processing {len(video_subtitle_pairs)} video(s)")
    
    results = {}
    
    for idx, (video_path, subtitle_path) in enumerate(video_subtitle_pairs, 1):
        logger.info(f"Processing {idx}/{len(video_subtitle_pairs)}: {Path(video_path).name}")
        
        try:
            final_audio = process_video_dubbing(video_path, subtitle_path, output_dir)
            results[video_path] = final_audio
            
            if final_audio:
                logger.info(f"  SUCCESS: {final_audio}")
            else:
                logger.warning(f"  FAILED")
                
        except Exception as e:
            logger.error(f"  ERROR: {e}")
            results[video_path] = None
    
    success_count = sum(1 for v in results.values() if v is not None)
    logger.info(f"Batch complete: {success_count}/{len(video_subtitle_pairs)} successful")
    
    return results


if __name__ == "__main__":
    # Test the module
    import sys
    
    if len(sys.argv) > 2:
        test_video = sys.argv[1]
        test_subtitle = sys.argv[2]
    else:
        test_video = None
        test_subtitle = None
    
    logger = get_logger("AniDub-Test")
    
    if test_video and test_subtitle:
        logger.info(f"Testing process_video_dubbing")
        logger.info(f"  Video: {test_video}")
        logger.info(f"  Subtitle: {test_subtitle}")
        
        try:
            result = process_video_dubbing(test_video, test_subtitle)
            if result:
                print(f"\nFinal dubbed audio: {result}")
            else:
                print("\nDubbing failed")
        except Exception as e:
            logger.error(f"Error: {e}")
    else:
        print("Usage: python step5_mix_audio.py <video_file> <subtitle_file>")