# -*- coding: utf-8 -*-
"""Генерация плейсхолдера static/images/default-avatar.png (серый силуэт)."""
import os
from PIL import Image, ImageDraw

SIZE = 200
img = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# Круг-фон
d.ellipse((0, 0, SIZE - 1, SIZE - 1), fill=(148, 163, 184, 255))
# Голова
d.ellipse((SIZE * 0.30, SIZE * 0.18, SIZE * 0.70, SIZE * 0.58), fill=(226, 232, 240, 255))
# Плечи
d.ellipse((SIZE * 0.16, SIZE * 0.56, SIZE * 0.84, SIZE * 1.15), fill=(226, 232, 240, 255))

os.makedirs('static/images', exist_ok=True)
img.save('static/images/default-avatar.png', optimize=True)
print('OK static/images/default-avatar.png')
