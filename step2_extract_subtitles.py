"""
Step 2: Extract English subtitles from video files.

This module finds and extracts English subtitle streams from video files
(primarily MKV format). Uses FFprobe to detect streams and FFmpeg to extract.

Process:
1. Use ffprobe to find all subtitle streams in video
2. Identify English subtitles by language tag (eng)
3. Extract using ffmpeg, converting to SRT format

Functions:
- get_subtitle_streams(): List all subtitle streams in video
- find_english_subtitles(): Find English subtitle streams
- extract_subtitle_stream(): Extract specific subtitle to file
- extract_english_subtitles(): Main function - find and extract
- batch_extract_subtitles(): Process multiple videos
"""
import subprocess
import json
from pathlib import Path
from typing import List, Dict, Optional
from logger_utils import get_logger


def get_subtitle_streams(video_path: str) -> List[Dict[str, any]]:
    """
    Get all subtitle streams from a video file.
    
    What: Uses ffprobe to query video file for all subtitle streams
    and returns metadata about each (index, language, codec, title).
    
    Why: Before extracting subtitles, we need to know what subtitle
    streams exist in the video and their properties.
    
    How it works:
    1. Run ffprobe with JSON output to get stream info
    2. Parse the JSON response
    3. Filter for subtitle streams only (codec_type = subtitle)
    4. Extract language, title, and disposition for each stream
    
    Args:
        video_path: Path to the video file.
    
    Returns:
        List of dictionaries with subtitle stream info (index, language, codec, title)
    """
    logger = get_logger("AniDub-Step2")
    logger.step("GET_SUBTITLE_STREAMS", f"Analyzing video: {video_path}")
    logger.debug(f"Running ffprobe to detect subtitle streams")
    
    # Step 2.1: Run ffprobe to get stream info
    cmd = [
        'ffprobe',
        '-v', 'quiet',
        '-print_format', 'json',
        '-show_streams',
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
        
        # Step 2.2: Parse the output
        data = json.loads(result.stdout)
        streams = data.get('streams', [])
        
        logger.info(f"Found {len(streams)} subtitle stream(s)")
        
        subtitle_streams = []
        for stream in streams:
            stream_info = {
                'index': stream.get('index'),
                'codec_name': stream.get('codec_name'),
                'language': stream.get('tags', {}).get('language', 'und'),
                'title': stream.get('tags', {}).get('title', ''),
                'disposition': stream.get('disposition', {})
            }
            subtitle_streams.append(stream_info)
            
            logger.debug(f"  Stream #{stream_info['index']}: {stream_info['codec_name']} - lang: {stream_info['language']}")
        
        return subtitle_streams
        
    except subprocess.TimeoutExpired:
        logger.error("ffprobe timed out")
        return []
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse ffprobe output: {e}")
        return []
    except FileNotFoundError:
        logger.error("ffprobe not found. Please install FFmpeg.")
        raise RuntimeError("FFmpeg/FFprobe not installed. Please install from https://ffmpeg.org/")
    except Exception as e:
        logger.error(f"Error getting subtitle streams: {e}")
        return []


def find_english_subtitles(subtitle_streams: List[Dict[str, any]]) -> Optional[Dict[str, any]]:
    """
    Find English subtitle streams from the list.
    
    What: Searches through all subtitle streams to find English ones.
    
    Why: We need the English subtitle track to convert to speech.
    Not all videos have English subtitles, so we need to search.
    
    How it works:
    1. Look for language tag 'eng' or 'english'
    2. Also check title field for 'english' keyword
    3. Prefer "default" or "forced" streams if available
    4. Return first match or None if no English subtitles found
    
    Args:
        subtitle_streams: List of subtitle stream dictionaries.
    
    Returns:
        The best English subtitle stream or None if not found.
    """
    logger = get_logger("AniDub-Step2")
    logger.debug("Searching for English subtitles")
    
    english_streams = []
    
    for stream in subtitle_streams:
        lang = stream.get('language', '').lower()
        title = stream.get('title', '').lower()
        
        # Check if it's English
        if lang in ['eng', 'english'] or 'english' in title:
            english_streams.append(stream)
            logger.debug(f"Found English subtitle: stream #{stream['index']} ({stream['codec_name']})")
    
    if not english_streams:
        logger.warning("No English subtitles found")
        return None
    
    # Prefer default/forced subtitles if available
    for stream in english_streams:
        disposition = stream.get('disposition', {})
        if disposition.get('default') or disposition.get('forced'):
            logger.info(f"Selected default English subtitle stream #{stream['index']}")
            return stream
    
    # Return first English stream
    selected = english_streams[0]
    logger.info(f"Selected English subtitle stream #{selected['index']}")
    return selected


def extract_subtitle_stream(video_path: str, stream_index: int, output_path: str, output_format: str = 'srt') -> bool:
    """
    Extract a specific subtitle stream from a video file.
    
    Args:
        video_path: Path to the input video file.
        stream_index: The subtitle stream index to extract.
        output_path: Path for the output subtitle file.
        output_format: Output format (srt, ass, sub, etc.)
    
    Returns:
        True if extraction successful, False otherwise.
    """
    logger = get_logger("AniDub-Step2")
    logger.step("EXTRACT_SUBTITLE", f"Extracting stream #{stream_index} from {Path(video_path).name}")
    
    # Ensure output directory exists
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    
    # Step 2.3: Extract subtitle using ffmpeg
    # For SRT format, we use subrip codec
    if output_format == 'srt':
        codec = 'srt'
    elif output_format == 'ass':
        codec = 'ass'
    else:
        codec = 'copy'  # Keep original format
    
    cmd = [
        'ffmpeg',
        '-y',  # Overwrite output
        '-i', video_path,
        '-map', f'0:s:{stream_index}?',
        '-c:s', codec,
        output_path
    ]
    
    logger.debug(f"Running ffmpeg command: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=300  # 5 minutes timeout
        )
        
        if result.returncode != 0:
            logger.error(f"ffmpeg failed: {result.stderr}")
            return False
        
        # Verify output file exists
        if output_file.exists():
            size = output_file.stat().st_size
            logger.info(f"Subtitle extracted: {output_path} ({size} bytes)")
            return True
        else:
            logger.error("Subtitle file was not created")
            return False
            
    except subprocess.TimeoutExpired:
        logger.error("Subtitle extraction timed out")
        return False
    except Exception as e:
        logger.error(f"Error extracting subtitle: {e}")
        return False


def extract_english_subtitles(video_path: str, output_dir: str = None) -> Optional[str]:
    """
    Extract English subtitles from a video file.
    
    Main function that coordinates finding and extracting English subtitles.
    
    Args:
        video_path: Path to the video file.
        output_dir: Directory to save extracted subtitles. 
                    If None, uses video's directory with '_subtitles' suffix.
    
    Returns:
        Path to extracted subtitle file, or None if extraction failed.
    
    Flow:
        1. Get all subtitle streams from video
        2. Find English subtitle stream
        3. Extract the English subtitle to file
        4. Return the path to extracted subtitle
    """
    logger = get_logger("AniDub-Step2")
    logger.step("EXTRACT_ENGLISH_SUBTITLES", f"Processing: {video_path}")
    
    video_path_obj = Path(video_path)
    
    # Determine output directory
    if output_dir is None:
        output_dir = video_path_obj.parent / f"{video_path_obj.stem}_subtitles"
    else:
        output_dir = Path(output_dir)
    
    # Step 2.1: Get subtitle streams
    logger.debug("Step 2.1: Getting subtitle streams")
    subtitle_streams = get_subtitle_streams(video_path)
    
    if not subtitle_streams:
        logger.warning("No subtitle streams found in video")
        return None
    
    # Step 2.2: Find English subtitles
    logger.debug("Step 2.2: Finding English subtitles")
    english_stream = find_english_subtitles(subtitle_streams)
    
    if english_stream is None:
        logger.warning("No English subtitle stream found")
        return None
    
    # Step 2.3: Extract subtitle
    logger.debug("Step 2.3: Extracting subtitle stream")
    
    output_filename = f"{video_path_obj.stem}_english.srt"
    output_path = output_dir / output_filename
    
    success = extract_subtitle_stream(
        video_path,
        english_stream['index'],
        str(output_path),
        'srt'
    )
    
    if success:
        logger.info(f"English subtitles extracted successfully: {output_path}")
        return str(output_path)
    else:
        logger.error("Failed to extract English subtitles")
        return None


def batch_extract_subtitles(video_paths: List[str], output_base_dir: str = None) -> Dict[str, Optional[str]]:
    """
    Extract English subtitles from multiple video files.
    
    Args:
        video_paths: List of paths to video files.
        output_base_dir: Base directory for output. If None, each video gets its own folder.
    
    Returns:
        Dictionary mapping video path to extracted subtitle path (or None if failed).
    """
    logger = get_logger("AniDub-Step2")
    logger.step("BATCH_EXTRACT", f"Processing {len(video_paths)} video(s)")
    
    results = {}
    
    for idx, video_path in enumerate(video_paths, 1):
        logger.info(f"Processing video {idx}/{len(video_paths)}: {Path(video_path).name}")
        
        output_dir = None
        if output_base_dir:
            video_name = Path(video_path).stem
            output_dir = Path(output_base_dir) / f"{video_name}_subtitles"
        
        try:
            subtitle_path = extract_english_subtitles(video_path, output_dir)
            results[video_path] = subtitle_path
            
            if subtitle_path:
                logger.info(f"  SUCCESS: {subtitle_path}")
            else:
                logger.warning(f"  FAILED: No English subtitles found")
                
        except Exception as e:
            logger.error(f"  ERROR: {e}")
            results[video_path] = None
    
    # Summary
    success_count = sum(1 for v in results.values() if v is not None)
    logger.info(f"Batch complete: {success_count}/{len(video_paths)} successful")
    
    return results


if __name__ == "__main__":
    # Test the module
    import sys
    
    if len(sys.argv) > 1:
        test_video = sys.argv[1]
    else:
        test_video = None
    
    logger = get_logger("AniDub-Test")
    
    if test_video:
        logger.info(f"Testing extract_english_subtitles with: {test_video}")
        
        try:
            subtitle_path = extract_english_subtitles(test_video)
            if subtitle_path:
                print(f"\nExtracted: {subtitle_path}")
            else:
                print("\nNo English subtitles found")
        except Exception as e:
            logger.error(f"Error: {e}")
    else:
        print("Usage: python step2_extract_subtitles.py <video_file>")