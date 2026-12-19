import unittest

from zz_discovery import __version__


class TestSmoke(unittest.TestCase):
    def test_version_defined(self) -> None:
        self.assertEqual(__version__, "0.1.0")


if __name__ == "__main__":
    unittest.main()
