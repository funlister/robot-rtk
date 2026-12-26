"""Выбор портов и шрифтов OmniTune без открытия последовательного порта."""
import re


def port_choices(ports, platform):
    devices = {p.device for p in ports if p.device}
    if platform == 'win32':
        devices.add('COM3')  # прежний стартовый выбор Windows

    def key(device):
        match = re.fullmatch(r'(.*?)(\d+)', device)
        prefix, number = (match[1].lower(), int(match[2])) if match else (device.lower(), 0)
        if platform == 'win32':
            priority = 0 if device == 'COM3' else 1
        elif platform.startswith('linux'):
            priority = 0 if prefix == '/dev/ttyusb' else 1 if prefix == '/dev/ttyacm' else 2
        else:
            priority = 0
        return priority, prefix, number

    return sorted(devices, key=key)


def ui_font(platform, families, fallback):
    available = {name.casefold(): name for name in families}
    preferred = ('Segoe UI',) if platform == 'win32' else ('DejaVu Sans', 'Liberation Sans')
    return next((available[name.casefold()] for name in preferred if name.casefold() in available), fallback)
