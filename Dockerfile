FROM python:3.14-slim AS deps
RUN apt-get update && apt-get install -y --no-install-recommends age ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-cloud.txt ./
RUN pip install --no-cache-dir -r requirements-cloud.txt

FROM deps
ENV APP_ENV=production PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 KEEPSAKES_MODE=cloud APP_PORT=8080 KEEPSAKES_DATA_DIR=/data
COPY photo_imports.py riders.py redeemers.py stamps.py periods.py redemption.py stories.py places.py app.py people.py albums.py timeline.py settings.py personal.py library_search.py cloud_view.py saved_backup.py saved_sync.py backup_worker.py ./
COPY static/photoswipe/ static/photoswipe/
COPY static/justified-layout/ static/justified-layout/
COPY static/imports.css static/imports.js static/periods.js static/redemption.js static/redemption.css static/album.js static/journal.js static/
COPY static/record.js static/record.css static/media.js static/media.css static/gallery.js static/gallery.css static/
COPY static/widgets.css static/widgets.js static/shell.js static/shell.css static/riders.js static/redemptions.js static/redeemers.js static/people.js static/albums.js static/albums.css static/timeline.js static/library.css static/library.js static/covers.svg static/session.js static/personal.css static/personal.js static/
COPY static/dashboard.css static/lake.svg static/story-print.css static/stories.js static/places.js static/geography.json static/map.js static/map.css static/
COPY templates/imports.html templates/actions.html templates/shell.html templates/riders.html templates/redemptions.html templates/redeemers.html templates/stories.html templates/places.html templates/map.html templates/calendar.html templates/memory.html templates/people.html templates/albums.html templates/timeline.html templates/library.html templates/saved.html templates/
RUN useradd --uid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin keepsakes && chmod -R a+rX /app
USER 10001:10001
EXPOSE 8080
CMD ["python", "app.py"]
