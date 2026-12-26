# Автоматические проверки протокола и расчётов без подключения оборудования.
"""Проверка расчётов, протокола и отправки STOP без оборудования."""
import unittest
from unittest.mock import patch
from robot import Robot, State, frame, mix, rpm_from_twist


class TestRobot(unittest.TestCase):
    def test_motion(self):
        self.assertEqual(mix(40,0,0,90), (40,40,40,40))
        self.assertEqual(mix(0,40,0,90), (-40,40,40,-40))
        self.assertEqual(mix(0,0,40,90), (-40,40,-40,40))
        self.assertEqual(mix(70,70,0,90), (0,90,90,0))
        self.assertEqual(mix(0,0,0,90), (0,0,0,0))

    def test_scale(self):
        self.assertEqual(rpm_from_twist(.1,0,0,.03,.20,.2,80,"mecanum-x"), (32,)*4)
        self.assertEqual(rpm_from_twist(.1,0,0,.03,.20,.2,80,"omni-45"), (23,)*4)
        with self.assertRaises(ValueError):
            rpm_from_twist(.1,0,0,0,.20,.2,80,"mecanum-x")

    def test_protocol(self):
        self.assertEqual(frame("P",[0,-5,0,9]), "P 0 -5 0 9")
        for bad in ([91,0,0,0],[1,2,3],[-1.2,0,0,0]):
            with self.assertRaises(ValueError):
                frame("P",bad)
        state = State.parse("T P 1 2 -3 4 5 6 -7 8 9 10 -11 12")
        self.assertEqual(state.ticks, (1,2,-3,4))
        self.assertEqual(state.pwm, (5,6,-7,8))
        self.assertEqual(state.rpm, (9,10,-11,12))

    def test_link(self):
        r = Robot("mock")
        sent = []
        r.send = sent.append
        r.read = iter(["OK ARM","T P 1 0 0 0 10 0 0 0 0 0 0 0","OK STOP"]).__next__
        with patch("robot.time.monotonic",side_effect=[0,0,0,0,.01,.1,.1,.1]):
            r.timed([10,0,0,0],.1)
        self.assertEqual(sent,["ARM","P 10 0 0 0","STOP"])

    def test_disconnect(self):
        r = Robot("mock")
        sent = []
        r.send = sent.append
        r.read = lambda: "OK ARM"
        with patch("robot.time.monotonic",side_effect=[0,0,0,0,.45]):
            with self.assertRaises(TimeoutError):
                r.timed([15]*4,1)
        self.assertEqual(sent[-1],"STOP")


if __name__ == "__main__":
    unittest.main()
