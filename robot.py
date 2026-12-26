# Клиент USB-протокола и расчёты команд для четырёх колёс.
"""USB-клиент для Omni4. Python 3.9+, pyserial 3.5."""
import argparse
from dataclasses import dataclass
import math
import time

ORDER = ("FL", "FR", "RL", "RR")
PWM_LIMIT = 90  # согласовать с Config.h при изменении LIMIT


def mix(forward, left, ccw, cap):
    """X сверху. +вперёд, +влево, +против часовой стрелки."""
    raw = (forward-left-ccw, forward+left+ccw,
           forward+left-ccw, forward-left+ccw)
    scale = cap / max(cap, *map(abs, raw))
    return tuple(round(x*scale) for x in raw)


def rpm_from_twist(vx, vy, omega, radius, length, track, max_rpm, layout):
    """СИ. length и track — расстояния между центрами колёс."""
    if min(radius, length, track, max_rpm) <= 0:
        raise ValueError("Размеры и предел должны быть положительными")
    if layout not in ("mecanum-x", "omni-45"):
        raise ValueError("Уточните схему шасси")
    factor = 60/(2*math.pi*radius)
    if layout == "omni-45":
        factor /= math.sqrt(2)
    return mix(vx*factor, vy*factor, omega*(length+track)*factor/2, max_rpm)


@dataclass
class State:
    mode: str
    ticks: tuple
    pwm: tuple
    rpm: tuple

    @classmethod
    def parse(cls, line):
        parts = line.split()
        if len(parts) != 14 or parts[0] != "T" or parts[1] not in ("S","A","P","R","K"):
            raise ValueError("Повреждённая телеметрия")
        nums = tuple(map(int, parts[2:]))
        return cls(parts[1], nums[:4], nums[4:8], nums[8:])


def frame(mode, values):
    if mode not in ("P", "R") or len(values) != 4:
        raise ValueError("Нужны режим P или R и четыре скорости")
    limit = PWM_LIMIT if mode == "P" else 9999
    if not all(type(v) is int and abs(v) <= limit for v in values):
        raise ValueError("Проверьте диапазон скоростей")
    return mode + " " + " ".join(map(str, values))


class Robot:
    def __init__(self, port):
        self.port = port
        self.link = None
        self.partial = bytearray()

    def __enter__(self):
        import serial
        self.link = serial.Serial(self.port, 115200, timeout=0.01, write_timeout=0.1)
        try:
            time.sleep(2)  # некоторые платы перезапускаются при открытии USB
            self.link.reset_input_buffer()
            self.stop()
            self.wait("OK STOP")
            return self
        except BaseException:
            self.link.close()
            raise

    def __exit__(self, *exc):
        try:
            self.stop()
            self.link.flush()
        finally:
            self.link.close()

    def send(self, line):
        self.link.write((line+"\n").encode("ascii"))

    def read(self):
        chunk = self.link.readline(180)
        self.partial.extend(chunk)
        if len(self.partial) > 180:
            raise RuntimeError("Слишком длинная строка от ESP32")
        if not self.partial.endswith(b"\n"):
            return ""
        line = self.partial.decode("ascii").strip()
        self.partial.clear()
        if line.startswith("ERR"):
            raise RuntimeError(line)
        return line

    def wait(self, ack):
        deadline = time.monotonic()+1
        while time.monotonic() < deadline:
            if self.read() == ack:
                return
        raise TimeoutError("Нет подтверждения "+ack)

    def stop(self):
        self.send("STOP")

    def arm(self):
        self.send("ARM")
        self.wait("OK ARM")

    def wheels(self, values, mode="P"):
        """Повторять каждые 50 мс после arm()."""
        self.send(frame(mode, values))

    def timed(self, values, seconds, mode="P"):
        """values=None — наблюдение при выключенных моторах."""
        if not 0 < seconds <= 30:
            raise ValueError("Допустимая длительность от 0 до 30 с, исключая 0")
        moving = values is not None
        if moving:
            command = frame(mode, values)
            self.arm()
        start = last_feedback = next_send = time.monotonic()
        try:
            while True:
                now = time.monotonic()
                if now-start >= seconds:
                    break
                if now-last_feedback > 0.4:
                    raise TimeoutError("Нет телеметрии")
                if moving and now >= next_send:
                    self.send(command)
                    next_send = now+0.05
                line = self.read()
                if line.startswith("T "):
                    state = State.parse(line)
                    last_feedback = time.monotonic()
                    if moving and state.mode == "S":
                        raise RuntimeError("Контроллер отключил приводы")
                    print(f"{now-start:5.2f} {state.mode} ticks={state.ticks} "
                          f"pwm={state.pwm} rpm={state.rpm}", flush=True)
        finally:
            self.stop()
        self.wait("OK STOP")


def main():
    parser = argparse.ArgumentParser(description="Omni4 / USB 115200")
    parser.add_argument("port", help="/dev/ttyUSB0 или COM5")
    parser.add_argument("--seconds", type=float, default=1.0)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("monitor", help="Показания без движения")
    sub.add_parser("stop")
    test = sub.add_parser("test", help="Краткая проверка одного колеса")
    test.add_argument("wheel", choices=ORDER)
    test.add_argument("pwm", type=int)
    for name in ("pwm", "rpm"):
        cmd = sub.add_parser(name)
        cmd.add_argument("values", nargs=4, type=int, metavar="N")
    drive = sub.add_parser("drive", help="Только после проверки установки колёс")
    drive.add_argument("layout", choices=("mecanum-x","omni-45"))
    for name in ("forward","left","ccw"):
        drive.add_argument(name, type=int)
    args = parser.parse_args()
    values, mode = None, "P"
    if args.action == "test":
        values = tuple(args.pwm if w==args.wheel else 0 for w in ORDER)
    elif args.action in ("pwm","rpm"):
        values = args.values
        mode = "R" if args.action == "rpm" else "P"
    elif args.action == "drive":
        if max(abs(args.forward),abs(args.left),abs(args.ccw)) > PWM_LIMIT:
            parser.error("Каждая компонента должна быть в пределах ±"+str(PWM_LIMIT))
        values = mix(args.forward,args.left,args.ccw,PWM_LIMIT)
    if values is not None:
        print("FL FR RL RR:", frame(mode, values))
    with Robot(args.port) as robot:
        if args.action != "stop":
            robot.timed(values, args.seconds, mode)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Прервано")
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error))
