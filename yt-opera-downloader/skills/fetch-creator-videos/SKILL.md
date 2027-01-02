---
name: fetch-creator-videos
description: Pobiera najnowszy film z kanału twórcy YouTube (CHANNEL_ID) albo z podanego linku i zapisuje plik .mp4 w folderze yt-opera. Użyj, gdy użytkownik chce pobrać film z YouTube do yt-opera.
---

# Instrukcja

Pobierasz film samodzielnie. Użytkownik niczego nie wkleja w przeglądarce.

1. Potrzebny jest link do filmu albo ID kanału (`UC...`, 24 znaki). Jeśli brakuje obu, zapytaj.
2. Pobieraj filmy użytkownika, na wolnej licencji albo za zgodą twórcy. Jeśli z rozmowy wynika, że zgody nie ma, nie pobieraj.
3. Uruchom w tle, bo długi film może się pobierać wiele minut:

   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/download_to_yt_opera.py" --url "<URL_WIDEO>"`

   Dla najnowszego filmu z kanału zamiast `--url` podaj `--channel-id "<CHANNEL_ID>"`. Inne opcje: `--out "<FOLDER>"`, `--height 2160` (4K; domyślnie do 1080p), `--force` (pobierz ponownie).
4. Jeśli skrypt zgłasza brak programów, zapytaj, czy zainstalować: `brew install yt-dlp ffmpeg deno`.
5. Podaj ścieżkę z linii „Pobrano” i rozdzielczość z linii „Jakość”. Jeśli jest poniżej HD, powiedz o tym; lepsza wersja mogła nie być dostępna. Bez tej linii film nie jest pobrany: podaj powód z komunikatu yt-dlp. Jeśli YouTube żąda logowania lub potwierdzenia, że to nie bot, nie obchodź tego i powiedz o tym użytkownikowi.
