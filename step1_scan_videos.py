"""
Step 1: Scan videos in a directory.

This module finds all video files in the specified directory to process.
Supports common video formats: MKV, MP4, AVI, MOV, WMV, FLV, WebM, M4V

Functions:
- scan_videos(): Find all video files in directory
- filter_videos_by_extension(): Filter videos by extension (e.g., MKV only)
- get_video_info(): Get video metadata (size, duration, etc.)
"""
import os
from pathlib import Path
from typing import List, Dict
from logger_utils import get_logger


SUPPORTED_VIDEO_EXTENSIONS = [
    '.mkv', '.mp4', '.avi', '.mov', '.wmv', '.flv', '.webm', '.m4v'
]


def scan_videos(directory_path: str) -> List[Dict[str, str]]:
    """
    Scan a directory for video files.
    
    What: Finds all video files in the specified directory and returns
    their metadata (path, name, extension, size).
    
    Why: This is the first step - we need to know what video files
    exist before we can process them.
    
    How it works:
    1. Validate the directory path exists
    2. Iterate through all files in the directory
    3. Check if file extension matches supported video formats
    4. Collect metadata for each matching file
    5. Return list of video information dictionaries
    
    Args:
        directory_path: Path to the directory containing video files.
    
    Returns:
        List of dictionaries with keys: 'path', 'name', 'extension', 'size', 'size_mb'
    """
    logger = get_logger("AniDub-Step1")
    logger.step("SCAN_VIDEOS", f"Starting scan of directory: {directory_path}")
    
    # Step 1.1: Validate directory exists
    # Why: Fail fast if the directory doesn't exist to provide clear error
    logger.debug(f"Validating directory path: {directory_path}")
    dir_path = Path(directory_path)
    
    if not dir_path.exists():
        logger.error(f"Directory does not exist: {directory_path}")
        raise FileNotFoundError(f"Directory not found: {directory_path}")
    
    if not dir_path.is_dir():
        logger.error(f"Path is not a directory: {directory_path}")
        raise NotADirectoryError(f"Not a directory: {directory_path}")
    
    logger.info(f"Directory validated successfully")
    
    # Step 1.2: Scan for video files
    # How: Use Path.iterdir() to get all entries, filter by extension
    logger.debug(f"Scanning for video files with extensions: {SUPPORTED_VIDEO_EXTENSIONS}")
    videos = []
    
    try:
        for file_path in dir_path.iterdir():
            # Skip directories, only process files
            # Why: We only want video files, not subdirectories
            if file_path.is_file():
                file_ext = file_path.suffix.lower()
                
                if file_ext in SUPPORTED_VIDEO_EXTENSIONS:
                    # Get file info - includes size for display
                    file_size = file_path.stat().st_size
                    
                    video_info = {
                        'path': str(file_path.absolute()),
                        'name': file_path.stem,  # filename without extension
                        'extension': file_ext,
                        'size': file_size,
                        'size_mb': round(file_size / (1024 * 1024), 2)
                    }
                    
                    videos.append(video_info)
                    logger.info(f"Found video: {file_path.name} ({video_info['size_mb']} MB)")
                    
    except PermissionError as e:
        logger.error(f"Permission denied accessing directory: {e}")
        raise
    except Exception as e:
        logger.error(f"Error scanning directory: {e}")
        raise
    
    # Step 1.3: Return results
    logger.info(f"Scan complete. Found {len(videos)} video file(s)")
    
    if not videos:
        logger.warning("No video files found in the specified directory")
    else:
        for idx, video in enumerate(videos, 1):
            logger.debug(f"  {idx}. {video['name']}{video['extension']} ({video['size_mb']} MB)")
    
    return videos


def get_video_info(video_path: str) -> Dict[str, str]:
    """
    Get detailed information about a single video file.
    
    Args:
        video_path: Path to the video file.
    
    Returns:
        Dictionary with video information.
    """
    logger = get_logger("AniDub-Step1")
    logger.debug(f"Getting info for video: {video_path}")
    
    path = Path(video_path)
    
    if not path.exists():
        logger.error(f"Video file not found: {video_path}")
        raise FileNotFoundError(f"Video not found: {video_path}")
    
    video_info = {
        'path': str(path.absolute()),
        'name': path.stem,
        'extension': path.suffix.lower(),
        'size': path.stat().st_size,
        'size_mb': round(path.stat().st_size / (1024 * 1024), 2)
    }
    
    logger.debug(f"Video info retrieved: {video_info}")
    return video_info


def filter_videos_by_extension(videos: List[Dict[str, str]], extensions: List[str]) -> List[Dict[str, str]]:
    """
    Filter video list by specific extensions.
    
    Args:
        videos: List of video dictionaries.
        extensions: List of extensions to include (e.g., ['.mkv', '.mp4'])
    
    Returns:
        Filtered list of videos.
    """
    logger = get_logger("AniDub-Step1")
    logger.debug(f"Filtering videos by extensions: {extensions}")
    
    extensions = [ext.lower() if ext.startswith('.') else f'.{ext.lower()}' for ext in extensions]
    
    filtered = [v for v in videos if v['extension'] in extensions]
    
    logger.info(f"Filtered {len(filtered)} videos from {len(videos)} total")
    return filtered


if __name__ == "__main__":
    # Test the module
    import sys
    
    if len(sys.argv) > 1:
        test_dir = sys.argv[1]
    else:
        test_dir = "."
    
    logger = get_logger("AniDub-Test")
    logger.info(f"Testing scan_videos with directory: {test_dir}")
    
    try:
        videos = scan_videos(test_dir)
        print(f"\nFound {len(videos)} videos:")
        for v in videos:
            print(f"  - {v['name']}{v['extension']} ({v['size_mb']} MB)")
    except Exception as e:
        logger.error(f"Error: {e}")