"""Offline compositing regression for the generated repository design project."""
import unittest


class DesignAssetsTest(unittest.TestCase):
    def test_generated_assets_compose_without_stale_pixels(self):
        try:
            from PIL import Image, ImageChops
        except ImportError:
            self.skipTest('design asset test requires Pillow')
        import make_design_screen as design
        if not (design.OUT / 'Picture' / '0010.bmp').exists():
            self.skipTest('run make_design_screen.py to generate the project assets first')

        with Image.open(design.OUT / 'Picture' / '0010.bmp') as background:
            self.assertEqual(background.size, (240, 240))
            result = background.convert('RGBA')
        for target, current, mode in ((5, 5, 0), (50, 50, 1), (50, 45, 1), (5, 5, 0), (0, 0, 0)):
            with self.subTest(target=target, current=current, mode=mode):
                with Image.open(design.OUT / 'Icon' / f'{1000 + target}.png') as ring:
                    result.alpha_composite(ring)
                for image, box in ((1100 + current, design.CURRENT), (1200 + mode, design.MODE)):
                    with Image.open(design.OUT / 'Icon' / f'{image}.png') as tile:
                        result.paste(tile, box[:2])
                ref = design.face(target, current, mode)
                self.assertIsNone(ImageChops.difference(result.convert('RGB'), ref.convert('RGB')).getbbox())


if __name__ == '__main__':
    unittest.main()
