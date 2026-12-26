"""Проверки выбора порта и шрифта без GUI и оборудования."""
import unittest
from types import SimpleNamespace


class TestUi(unittest.TestCase):
    def test_linux_ports(self):
        from omnitune_ui import port_choices
        ports = [SimpleNamespace(device=p) for p in
                 ('/dev/ttyACM0', '/dev/ttyUSB10', '/dev/ttyUSB2', '/dev/ttyUSB2')]
        self.assertEqual(port_choices(ports, 'linux'),
                         ['/dev/ttyUSB2', '/dev/ttyUSB10', '/dev/ttyACM0'])
        self.assertEqual(port_choices([], 'linux'), [])

    def test_windows_default(self):
        from omnitune_ui import port_choices
        ports = [SimpleNamespace(device=p) for p in ('COM7', 'COM10', 'COM2')]
        self.assertEqual(port_choices(ports, 'win32'), ['COM3', 'COM2', 'COM7', 'COM10'])

    def test_font_fallback(self):
        from omnitune_ui import ui_font
        self.assertEqual(ui_font('linux', ['DejaVu Sans', 'Segoe UI'], 'sans'), 'DejaVu Sans')
        self.assertEqual(ui_font('linux', [], 'sans'), 'sans')
        self.assertEqual(ui_font('win32', ['Segoe UI'], 'sans'), 'Segoe UI')


if __name__ == '__main__':
    unittest.main()
