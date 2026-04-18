"""
AniDub - Anime Dubbing Pipeline
Main entry point for the anime dubbing software.

This script orchestrates the complete dubbing pipeline:
1. Scan for video files
2. Extract English subtitles
3. Save subtitles to organized folder
4. Generate English dub audio from subtitles (TTS)
5. Mix Japanese audio (50% reduced) with English dub

Features:
- Smart resume with checkpoint system
- Parallel TTS processing for faster generation
- Progress tracking with ETA
- Quiet mode for better performance

Usage:
    python main.py <input_directory> [options]
    
Examples:
    python main.py C:/anime/episode1              # Basic usage
    python main.py . --quiet                       # Quiet mode (faster)
    python main.py . --resume                      # Resume from checkpoint
    python main.py . --skip-tts                    # Reuse existing dub audio
    python main.py . -q -r                         # Quiet + resume
    python main.py . --output C:/output            # Custom output dir

Requirements:
    - Python 3.8-3.12 (NOT 3.13+ due to pydub)
    - FFmpeg installed and in PATH
"""
import argparse
import sys
import json
import logging
import time
from pathlib import Path
from typing import List, Dict, Optional

from logger_utils import get_logger, AniDubLogger
from step1_scan_videos import scan_videos, filter_videos_by_extension
from step2_extract_subtitles import extract_english_subtitles, batch_extract_subtitles
from step3_save_subtitles import organize_subtitles, create_subtitles_folder
from step4_generate_dub import batch_generate_dub, generate_dub_with_silence
from step5_mix_audio import process_video_dubbing, batch_mix_audio


class AniDubPipeline:
    """
    Main pipeline class that orchestrates all dubbing steps.
    """
    
    def __init__(self, input_dir: str, output_dir: str = None, log_dir: str = None, 
                 quiet: bool = False, resume: bool = False, status_interval: int = 10):
        """
        Initialize the pipeline.
        
        Args:
            input_dir: Directory containing video files.
            output_dir: Directory for output files (default: input_dir + "_dubbed").
            log_dir: Directory for log files.
            quiet: If True, minimize logging for performance.
            resume: If True, resume from checkpoint.
            status_interval: Seconds between status updates.
        
        Why separate output_dir: Allows user to keep original files intact
        and have dubbed versions in a separate location.
        """
        self.input_dir = Path(input_dir)
        # Output dir uses parent to avoid cluttering input directory with temp files
        self.output_dir = Path(output_dir) if output_dir else self.input_dir.parent / f"{self.input_dir.name}_dubbed"
        self.log_dir = Path(log_dir) if log_dir else self.input_dir / "logs"
        self.quiet = quiet
        self.resume = resume
        self.status_interval = status_interval
        
        # Initialize logger
        log_level = logging.WARNING if quiet else logging.DEBUG
        self.logger = get_logger("AniDub", str(self.log_dir), level=log_level)
        
        # State tracking - these persist across steps within a pipeline run
        # videos: list of all discovered video files with metadata
        # subtitles: dict mapping video_path -> subtitle_file_path
        # dub_files: dict mapping subtitle_path -> dub_audio_path
        self.videos: List[Dict] = []
        self.subtitles: Dict[str, str] = {}
        self.dub_files: Dict[str, str] = {}
        
        # Checkpoint file - stores progress to enable resume after interruption
        # Format: {step_name: {timestamp, data: {key: value}}}
        self.checkpoint_file = self.output_dir / ".checkpoint.json"
        self.checkpoint = self.load_checkpoint() if resume else {}
        
    def load_checkpoint(self) -> Dict:
        """
        Load checkpoint data from file.
        
        How it works:
        1. Checks if checkpoint file exists
        2. Reads JSON data containing previous step completion status
        3. Returns dict with step names as keys
        
        Why: Enables resuming pipeline after interruption without
        redoing completed steps.
        """
        if self.checkpoint_file.exists():
            try:
                with open(self.checkpoint_file, 'r') as f:
                    return json.load(f)
            except:
                pass
        return {}
    
    def save_checkpoint(self, step: str, data: Dict = None):
        """
        Save checkpoint with current progress.
        
        What it saves:
        - Which step was just completed
        - Timestamp for ordering
        - Additional data (video count, subtitle count, etc.)
        
        Why: If pipeline is interrupted, we can skip this step on resume.
        """
        self.checkpoint[step] = {
            'timestamp': time.time(),
            'data': data or {}
        }
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            with open(self.checkpoint_file, 'w') as f:
                json.dump(self.checkpoint, f, indent=2)
        except Exception as e:
            self.logger.warning(f"Failed to save checkpoint: {e}")
    
    def is_step_completed(self, step: str, video_path: str = None) -> bool:
        """Check if a step is already completed."""
        if step not in self.checkpoint:
            return False
        if video_path:
            return self.checkpoint.get(step, {}).get('data', {}).get('video') == str(video_path)
        return True
    
    def print_status(self, step: str, progress: float, message: str = ""):
        """Print progress status to console."""
        if self.quiet:
            # In quiet mode, only print minimal progress
            bar_length = 30
            filled = int(bar_length * progress)
            bar = '=' * filled + '-' * (bar_length - filled)
            print(f"\r[{bar}] {progress*100:.1f}% - {step} {message}", end='', flush=True)
        else:
            self.logger.info(f"Progress: {progress*100:.1f}% - {step} {message}")
        
    def validate_environment(self) -> bool:
        """
        Check if all required tools are available.
        
        What it checks:
        1. FFmpeg - for extracting audio/subtitles from video files
        2. pydub - for audio manipulation
        3. edge-tts - for text-to-speech generation
        
        Why: These are external dependencies that must be present
        for the pipeline to function. Checks early to fail fast.
        
        Returns:
            True if all tools are available.
        """
        self.logger.step("VALIDATE_ENVIRONMENT", "Checking required tools...")
        
        # Check FFmpeg - try multiple locations on Windows
        ffmpeg_found = False
        try:
            import subprocess
            import os
            
            # Try ffmpeg command first
            result = subprocess.run(
                ['ffmpeg', '-version'],
                capture_output=True,
                timeout=5
            )
            if result.returncode == 0:
                self.logger.info("FFmpeg: OK")
                ffmpeg_found = True
        except FileNotFoundError:
            # Try common Windows installation paths
            common_paths = [
                r"C:\ffmpeg\bin\ffmpeg.exe",
                r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
                r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
            ]
            ffmpeg_found = False
            for path in common_paths:
                if os.path.exists(path):
                    # Add to PATH temporarily
                    bin_dir = os.path.dirname(path)
                    os.environ['PATH'] = bin_dir + os.pathsep + os.environ['PATH']
                    self.logger.info(f"FFmpeg found at: {path}")
                    ffmpeg_found = True
                    break
            
            if not ffmpeg_found:
                self.logger.error("FFmpeg not installed. Please install from https://ffmpeg.org/")
                return False
        except Exception as e:
            self.logger.error(f"FFmpeg check failed: {e}")
            return False
        
        # Check Python libraries
        try:
            import pydub
            self.logger.info("pydub: OK")
        except ImportError:
            self.logger.warning("pydub not installed. Install with: pip install pydub")
        
        try:
            import edge_tts
            self.logger.info("edge-tts: OK")
        except ImportError:
            self.logger.warning("edge-tts not installed. Install with: pip install edge-tts")
        
        return True
    
    def run_step1_scan_videos(self) -> List[Dict]:
        """
        Step 1: Scan directory for video files.
        
        What it does:
        - Uses step1 module to find all video files in input directory
        - Prefers MKV files (better subtitle support)
        - Returns list with video metadata (path, name, size)
        
        How it works:
        1. Scan directory for files with video extensions
        2. Filter to prefer .mkv files (most common for anime)
        3. Return list of video dictionaries
        
        Returns:
            List of video file dictionaries.
        """
        self.logger.step("STEP_1", "Scanning for video files...")
        
        self.videos = scan_videos(str(self.input_dir))
        
        if not self.videos:
            self.logger.error("No video files found in directory")
            return []
        
        self.logger.info(f"Found {len(self.videos)} video file(s)")
        
        # Prefer MKV files
        mkv_videos = filter_videos_by_extension(self.videos, ['.mkv'])
        if mkv_videos:
            self.videos = mkv_videos
            self.logger.info(f"Using {len(mkv_videos)} MKV file(s)")
        
        return self.videos
    
    def run_step2_extract_subtitles(self) -> Dict[str, Optional[str]]:
        """
        Step 2: Extract English subtitles from videos.
        
        What it does:
        - Uses FFprobe to find subtitle streams in each video
        - Identifies English subtitles by language tag (eng)
        - Extracts subtitles to SRT format using FFmpeg
        
        How it works:
        1. For each video, use ffprobe to list all subtitle streams
        2. Find stream with language="eng" (English)
        3. Extract using ffmpeg, convert to SRT format
        4. Return dict mapping video_path -> subtitle_path
        
        Returns:
            Dictionary mapping video path to subtitle path.
        """
        self.logger.step("STEP_2", "Extracting English subtitles...")
        
        if not self.videos:
            self.logger.error("No videos to process (run step 1 first)")
            return {}
        
        # Create subtitles extraction folder
        subtitles_base = self.input_dir
        
        video_paths = [v['path'] for v in self.videos]
        self.subtitles = batch_extract_subtitles(video_paths, str(subtitles_base))
        
        success_count = sum(1 for v in self.subtitles.values() if v)
        self.logger.info(f"Extracted {success_count}/{len(self.videos)} subtitle file(s)")
        
        return self.subtitles
    
    def run_step3_organize_subtitles(self) -> List[str]:
        """
        Step 3: Organize subtitles into a single folder.
        
        What it does:
        - Creates a 'subtitles' folder in the input directory
        - Finds all extracted subtitle files (from step 2)
        - Copies them to the organized folder with clean names
        
        Why: Having all subtitles in one place makes step 4
        (TTS generation) easier - no need to search multiple dirs.
        
        Returns:
            List of organized subtitle file paths.
        """
        self.logger.step("STEP_3", "Organizing subtitles...")
        
        organized = organize_subtitles(str(self.input_dir))
        
        self.logger.info(f"Organized {len(organized)} subtitle file(s) into 'subtitles' folder")
        
        return organized
    
    def run_step4_generate_dub(self) -> Dict[str, bool]:
        """
        Step 4: Generate English dub audio from subtitles.
        
        What it does:
        - Uses Edge TTS (Microsoft's neural text-to-speech)
        - Converts each subtitle entry to speech audio
        - Times the speech to match subtitle duration
        - Adds silence in gaps between dialogue
        
        How it works:
        1. Parse SRT files to get subtitle entries with timing
        2. For each entry, generate TTS audio segment
        3. Adjust audio speed to fit subtitle duration
        4. Combine all segments with proper timing
        5. Save as MP3 file
        
        Why Edge TTS: Free, high-quality neural voices, no API key needed.
        
        Returns:
            Dictionary mapping subtitle path to success status.
        """
        self.logger.step("STEP_4", "Generating English dub audio...")
        
        # Get subtitle files from step 3
        subtitle_files = []
        subtitles_dir = self.input_dir / "subtitles"
        
        if subtitles_dir.exists():
            subtitle_files = list(subtitles_dir.glob("*.srt"))
        else:
            # Use extracted subtitles from step 2
            subtitle_files = [Path(v) for v in self.subtitles.values() if v]
        
        if not subtitle_files:
            self.logger.error("No subtitle files found (run step 2/3 first)")
            return {}
        
        # Create dub output directory
        dub_output_dir = self.output_dir / "dub_audio"
        dub_output_dir.mkdir(parents=True, exist_ok=True)
        
        # Generate dub for each subtitle
        subtitle_paths = [str(s) for s in subtitle_files]
        self.dub_files = batch_generate_dub(subtitle_paths, str(dub_output_dir))
        
        success_count = sum(1 for v in self.dub_files.values() if v)
        self.logger.info(f"Generated {success_count}/{len(subtitle_files)} dub audio file(s)")
        
        return self.dub_files
    
    def run_step5_mix_audio(self) -> Dict[str, Optional[str]]:
        """
        Step 5: Mix Japanese audio with English dub and embed in video.
        
        What it does:
        - Extracts original Japanese audio from video (using FFmpeg)
        - Reduces Japanese audio volume by 50% (preserves music/SFX)
        - Generates English dub from subtitles (TTS)
        - Mixes Japanese (50%) + English together
        - Embeds mixed audio as NEW audio track in video file
        - Sets the new "English Dub" track as DEFAULT (plays automatically)
        
        How it works:
        1. Use FFmpeg to extract Japanese audio track from video
        2. Use pydub to reduce volume by 6dB (≈50%)
        3. Generate English TTS audio from subtitles (step 4)
        4. Mix both audio tracks using pydub.overlay()
        5. Use FFmpeg to create new video with both audio tracks
        6. Set new English Dub track as default
        
        Why 50% reduction: Keeps Japanese background (music, SFX, ambiance)
        audible but makes English dub clearly understandable.
        
        Output: New video file with:
        - Original video track
        - Original Japanese audio (kept for reference)
        - English Dub track (Japanese 50% + English) - DEFAULT
        
        Returns:
            Dictionary mapping video path to final dubbed video path.
        """
        self.logger.step("STEP_5", "Mixing Japanese audio with English dub...")
        
        if not self.videos:
            self.logger.error("No videos to process (run step 1 first)")
            return {}
        
        # Create video-subtitle pairs
        video_subtitle_pairs = []
        
        for video in self.videos:
            video_path = video['path']
            video_name = video['name']
            
            # Find matching subtitle
            subtitle_path = self.subtitles.get(video_path)
            
            if not subtitle_path:
                # Try to find in organized subtitles
                subtitles_dir = self.input_dir / "subtitles"
                if subtitles_dir.exists():
                    matching = list(subtitles_dir.glob(f"{video_name}*.srt"))
                    if matching:
                        subtitle_path = str(matching[0])
            
            if subtitle_path:
                video_subtitle_pairs.append((video_path, subtitle_path))
            else:
                self.logger.warning(f"No subtitle found for: {video_name}")
        
        if not video_subtitle_pairs:
            self.logger.error("No video-subtitle pairs to process")
            return {}
        
        # Process each video
        results = {}
        
        for video_path, subtitle_path in video_subtitle_pairs:
            self.logger.info(f"Processing: {Path(video_path).name}")
            
            try:
                final_audio = process_video_dubbing(
                    video_path,
                    subtitle_path,
                    str(self.output_dir)
                )
                results[video_path] = final_audio
                
                if final_audio:
                    self.logger.info(f"  SUCCESS: {final_audio}")
                else:
                    self.logger.warning(f"  FAILED")
                    
            except Exception as e:
                self.logger.error(f"  ERROR: {e}")
                results[video_path] = None
        
        success_count = sum(1 for v in results.values() if v)
        self.logger.info(f"Dubbing complete: {success_count}/{len(video_subtitle_pairs)} successful")
        
        return results
    
    def run_full_pipeline(self, skip_tts: bool = False) -> Dict[str, Optional[str]]:
        """
        Run the complete dubbing pipeline.
        
        Pipeline flow (what happens and why):
        
        1. Validate Environment (validate_environment)
           Why: Fail fast if FFmpeg or required libraries are missing
           Checks: FFmpeg, pydub, edge-tts are installed
        
        2. Step 1: Scan Videos (run_step1_scan_videos)
           What: Find all video files in input directory
           Why: Need to know what files to process
        
        3. Step 2: Extract Subtitles (run_step2_extract_subtitles)
           What: Extract English subtitle track from each video
           Why: Need the English text to convert to speech
        
        4. Step 3: Organize Subtitles (run_step3_organize_subtitles)
           What: Copy all subtitles to a single 'subtitles' folder
           Why: Simplifies step 4 - one place to look for SRT files
        
        5. Step 4: Generate Dub (run_step4_generate_dub) [optional with --skip-tts]
           What: Convert subtitles to English speech using TTS
           Why: Create the English voice-over audio
           Note: Most time-consuming step (~10-20 min per episode)
        
        6. Step 5: Mix Audio (run_step5_mix_audio)
           What: Combine Japanese audio (50% vol) + English dub
           Why: Create final output with both language tracks
           Output: MP3 file with English dialogue over Japanese background
        
        Checkpoint system:
        - After each step, progress is saved to .checkpoint.json
        - On resume (--resume flag), completed steps are skipped
        - Enables resuming after interruption without restarting
        
        Args:
            skip_tts: If True, skip TTS generation (use existing dub files).
                      Why: Allows reusing TTS output from previous run.
        
        Returns:
            Dictionary mapping video path to final dubbed audio path.
        """
        self.logger.info("="*60)
        self.logger.info("Starting AniDub Pipeline")
        self.logger.info(f"Input: {self.input_dir}")
        self.logger.info(f"Output: {self.output_dir}")
        if self.quiet:
            self.logger.info("Running in quiet mode (use -v for details)")
        self.logger.info("="*60)
        
        # Validate environment
        if not self.validate_environment():
            self.logger.error("Environment validation failed")
            return {}
        
        # Create output directory
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Run steps with checkpoint support
        step1_done = self.is_step_completed('step1') and self.videos
        if not step1_done:
            self.run_step1_scan_videos()
            self.save_checkpoint('step1', {'videos': len(self.videos)})
        else:
            self.logger.info("Skipping step 1 (already completed)")
        
        if not self.videos:
            self.logger.error("No videos found. Exiting.")
            return {}
        
        step2_done = self.is_step_completed('step2')
        if not step2_done:
            self.run_step2_extract_subtitles()
            self.save_checkpoint('step2', {'subtitles': len(self.subtitles)})
        else:
            self.logger.info("Skipping step 2 (already completed)")
        
        step3_done = self.is_step_completed('step3')
        if not step3_done:
            self.run_step3_organize_subtitles()
            self.save_checkpoint('step3')
        else:
            self.logger.info("Skipping step 3 (already completed)")
        
        if not skip_tts:
            step4_done = self.is_step_completed('step4')
            if not step4_done:
                self.run_step4_generate_dub()
                self.save_checkpoint('step4', {'dub_files': len(self.dub_files)})
            else:
                self.logger.info("Skipping step 4 (already completed)")
        else:
            self.logger.info("Skipping TTS generation (--skip-tts flag)")
        
        results = self.run_step5_mix_audio()
        
        # Clear checkpoint on completion
        if self.checkpoint_file.exists():
            self.checkpoint_file.unlink()
        
        self.logger.info("="*60)
        self.logger.info("Pipeline Complete!")
        self.logger.info(f"Output directory: {self.output_dir}")
        self.logger.info("="*60)
        
        return results


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="AniDub - Anime Dubbing Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py C:/anime/episode1
  python main.py . --output C:/output
  python main.py . --skip-tts
        """
    )
    
    parser.add_argument(
        'input_dir',
        nargs='?',
        default='.',
        help='Directory containing video files (default: current directory)'
    )
    
    parser.add_argument(
        '--output', '-o',
        default=None,
        help='Output directory for dubbed files'
    )
    
    parser.add_argument(
        '--log-dir', '-l',
        default=None,
        help='Directory for log files'
    )
    
    parser.add_argument(
        '--skip-tts',
        action='store_true',
        help='Skip TTS generation (use existing dub audio)'
    )
    
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose debug logging'
    )
    
    parser.add_argument(
        '--quiet', '-q',
        action='store_true',
        help='Minimal logging for better performance'
    )
    
    parser.add_argument(
        '--resume', '-r',
        action='store_true',
        help='Resume from last checkpoint (skip completed steps)'
    )
    
    parser.add_argument(
        '--status-interval',
        type=int,
        default=10,
        help='Status update interval in seconds (default: 10)'
    )
    
    return parser.parse_args()


def main():
    """Main entry point."""
    args = parse_arguments()
    
    # Get input directory
    input_dir = args.input_dir
    
    if not Path(input_dir).exists():
        print(f"Error: Directory not found: {input_dir}")
        sys.exit(1)
    
    # Create and run pipeline
    pipeline = AniDubPipeline(
        input_dir=input_dir,
        output_dir=args.output,
        log_dir=args.log_dir,
        quiet=args.quiet,
        resume=args.resume,
        status_interval=args.status_interval
    )
    
    # Run the pipeline
    results = pipeline.run_full_pipeline(skip_tts=args.skip_tts)
    
    # Print summary
    success_count = sum(1 for v in results.values() if v)
    total_count = len(results)
    
    print(f"\n{'='*60}")
    print(f"Summary: {success_count}/{total_count} videos dubbed successfully")
    print(f"Output directory: {pipeline.output_dir}")
    print(f"{'='*60}")
    
    if success_count < total_count:
        sys.exit(1)


if __name__ == "__main__":
    main()