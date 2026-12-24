#!/usr/bin/env bash
# Печатает уменьшенные снимки экрана в журнал проверки: он доступен, даже если место для файлов сборки закончилось.
#   scripts/ci_shots.sh ПАПКА ШИРИНА
# Обратно: python scripts/ci_shots.py ЖУРНАЛ ПАПКА
set -uo pipefail
find "$1" -name '*.png' | sort | while read -r file; do
  if command -v sips >/dev/null; then
    sips -s format jpeg -s formatOptions 70 --resampleWidth "$2" "$file" --out shot.jpg >/dev/null
  elif command -v ffmpeg >/dev/null; then
    ffmpeg -nostdin -loglevel error -y -i "$file" -vf "scale=$2:-2" -q:v 4 shot.jpg
  else
    python -c "import cv2,sys; i=cv2.imread(sys.argv[1]); w=int(sys.argv[2]); cv2.imwrite('shot.jpg', cv2.resize(i,(w,i.shape[0]*w//i.shape[1]),interpolation=cv2.INTER_AREA),[1,80])" "$file" "$2"
  fi
  echo "SHOT-BEGIN $(basename "$file" .png)"
  base64 < shot.jpg | tr -d '\r\n' | fold -w 4000
  echo
  echo "SHOT-END"
done
rm -f shot.jpg
