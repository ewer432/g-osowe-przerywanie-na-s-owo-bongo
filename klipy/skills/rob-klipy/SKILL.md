---
name: rob-klipy
description: Robi pionowe klipy (TikTok, Shorts, Reels) z długiego nagrania, np. podcastu, streama lub wywiadu. Wybiera najmocniejsze momenty, tnie, kadruje na twarz, dodaje napisy po polsku lub angielsku i pisze haczyki oraz opisy. Użyj, gdy użytkownik chce klipy, shorty, clipping lub „wytnij najlepsze momenty”.
---

# Robienie klipów

Skrypt: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/klip.py"`. Wymaga `ffmpeg` (z libass) oraz `pip install faster-whisper opencv-python-headless`. Jeśli czegoś brakuje, zapytaj przed instalacją.

## 1. Sprawdź prawa i zasady
- Potrzebna jest zgoda twórcy, kampania dla klipujących albo własny materiał. Bez tego nie rób klipów do publikacji.
- Jeśli to kampania, przeczytaj jej zasady: długość, platformy, kraje, wymagane oznaczenia, zakazane tematy. Mają pierwszeństwo przed tym dokumentem.

## 2. Transkrypcja
`klip.py transcribe film.mp4 --lang pl` (albo `en`). Uruchom w tle. Przy polskim model `small` myli słowa; `--model medium` jest dokładniejszy, ale wolniejszy. Przeczytaj cały plik `.transcript.txt`, nie tylko początek.

## 3. Wybierz momenty
Wypisz 8–10 kandydatów, oceń każdy 0–2 w pięciu punktach i weź najlepsze (domyślnie 3):
1. **Haczyk:** pierwsze zdanie samo zatrzymuje (zaskoczenie, spór, liczba, wyznanie, pytanie).
2. **Samodzielność:** zrozumiały bez reszty nagrania.
3. **Emocja:** śmiech, złość, zachwyt, napięcie.
4. **Puenta:** kończy się odpowiedzią lub reakcją, a nie w pół myśli.
5. **Powód do wysłania dalej:** ktoś pomyśli „muszę to komuś pokazać”.

Odrzuć moment, który ma 0 za haczyk albo samodzielność. Zacznij od najmocniejszego zdania, bez powitań i „no więc”. Zwykle 15–45 s; dłużej tylko, gdy historia trzyma napięcie. Nie wycinaj zdania tak, żeby zmienić jego sens.

## 4. Haczyk na ekranie
Do 8 słów, bez powtarzania pierwszego zdania. Mówi, po co oglądać, ale nie zdradza puenty. Musi być prawdziwy. Do najlepszego klipu zrób dwie wersje haczyka, żeby użytkownik mógł je porównać.

## 5. Plan i cięcie
Zapisz `plan.json` obok transkrypcji i uruchom `klip.py cut plan.json`:

```json
{"transcript": "film.transcript.json", "clips": [
  {"name": "01-temat", "start": 44.2, "end": 62.4, "hook": "Tekst na ekranie",
   "replace": {"błędne": "poprawne"}}
]}
```

Opcjonalnie w klipie:
- `"layout"`: `auto` (domyślnie), `crop` (zawsze zbliżenie), `blur` (cały obraz na rozmytym tle, dobry do gier i slajdów).
- `"focus"`: 0–1, ręczny środek kadru w poziomie.
- `"subtitles"`: `[{"s": 30.9, "e": 32.9, "text": "..."}]`, tłumaczenie napisów z czasami z nagrania źródłowego.

Skrypt sam wycina dłuższą ciszę, wyrównuje głośność i zapisuje MP4 1080x1920. Czcionka: `--font`.

## 6. Kontrola przed oddaniem
Wyciągnij klatki (`ffmpeg -i klip.mp4 -vf "fps=1/3,scale=270:-1,tile=6x1" -frames:v 1 podglad.png`) i obejrzyj je. Sprawdź: twarz w kadrze, napisy bez błędów (popraw przez `replace`), początek i koniec nieucięte, haczyk nie zasłania twarzy. Nie oddawaj niesprawdzonego klipu.

## 7. Oddanie
Do każdego klipu podaj: dlaczego ten moment, opis, 3–5 hashtagów, platformę. Przypomnij o oznaczeniu reklamy przy płatnej kampanii. Klipy publikuje użytkownik. Nie obiecuj wyświetleń.

Gdy użytkownik poda wyniki, porównaj klipy między sobą: słaby początek oznacza zły haczyk, spadek w środku złe tempo. Zrób więcej tego, co zadziałało. Jeden udany klip to jeszcze nie reguła.
