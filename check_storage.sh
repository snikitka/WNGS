#!/bin/bash
# Быстрая проверка локального файлового хранилища и страниц
set -u
BASE=http://127.0.0.1:8095
for u in /health /static/s3/index/logo.png /static/s3/wngs/tasks/4_1N.jpg \
         /static/s3/music/songs/b_k.mp3 /static/s3/ludi/mama_1.jpg \
         /static/s3/index/css/fonts.css /static/s3/index/favicon.png; do
  curl -o /dev/null -s -m 10 -w "$u => %{http_code} %{time_total}s %{size_download}b\n" "$BASE$u"
done
echo "--- страницы ---"
for u in / /login /news /songs /about; do
  curl -o /dev/null -s -m 15 -w "$u => %{http_code} ttfb=%{time_starttransfer}s total=%{time_total}s %{size_download}b\n" "$BASE$u"
done
echo "--- остались ли внешние storage-623 в HTML главной ---"
curl -s -m 10 "$BASE/" | grep -o "storage-623[^\"']*" | head -5 || echo "нет (чисто)"
