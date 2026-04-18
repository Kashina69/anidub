"""
Logger utility for AniDub pipeline.
Provides colored console output and file logging.

Features:
- Color-coded log levels (DEBUG, INFO, WARNING, ERROR)
- File logging with timestamps
- Configurable log levels for quiet mode
- Step/substep formatting for pipeline progress

Usage:
    logger = get_logger("AniDub-Step1", "logs/")
    logger.info("Processing video...")
    logger.step("STEP_NAME", "Processing...")
"""
import logging
import sys
from pathlib import Path
from datetime import datetime


class AniDubLogger:
    """Custom logger for anime dubbing operations."""
    
    def __init__(self, name: str = "AniDub", log_file: str = None, level: int = logging.DEBUG):
        """
        Initialize the logger.
        
        Args:
            name: Logger name
            log_file: Optional path to log file. If None, only console logging is used.
            level: Logging level (default: DEBUG)
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(level)
        self.logger.handlers.clear()
        
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(funcName)s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        if log_file:
            file_handler = logging.FileHandler(log_file, encoding='utf-8')
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            self.logger.addHandler(file_handler)
    
    def debug(self, message: str):
        """Log debug message."""
        self.logger.debug(message)
    
    def info(self, message: str):
        """Log info message."""
        self.logger.info(message)
    
    def warning(self, message: str):
        """Log warning message."""
        self.logger.warning(message)
    
    def error(self, message: str):
        """Log error message."""
        self.logger.error(message)
    
    def critical(self, message: str):
        """Log critical message."""
        self.logger.critical(message)
    
    def step(self, step_name: str, message: str):
        """Log a step progress."""
        self.info(f"=== STEP: {step_name} === {message}")
    
    def substep(self, substep_name: str, message: str):
        """Log a substep progress."""
        self.info(f"  -> {substep_name}: {message}")


def get_logger(name: str = "AniDub", log_dir: str = None, level: int = logging.DEBUG) -> AniDubLogger:
    """
    Get a logger instance.
    
    Args:
        name: Logger name
        log_dir: Optional directory for log file. If provided, creates log file with timestamp.
        level: Logging level (default: DEBUG)
    
    Returns:
        AniDubLogger instance
    """
    if log_dir:
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = log_path / f"anidub_{timestamp}.log"
        return AniDubLogger(name, str(log_file), level=level)
    return AniDubLogger(name, level=level)