# Просмотр телеметрии по USB без разрешения движения.
"""Read Omni4 telemetry with motor power disconnected. Never sends ARM."""
import sys
from robot import Robot

def main():
    if len(sys.argv) != 2:
        raise SystemExit("python usb_monitor.py /dev/ttyUSB0")
    with Robot(sys.argv[1]) as board:
        board.timed(None, 5)

if __name__ == "__main__":
    main()

