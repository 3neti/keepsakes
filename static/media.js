export async function playAlbum(grid, opener) {
  const images = Array.from(grid.querySelectorAll('a[data-media]'), libraryEntry).filter(Boolean);
  if (!images.length) throw Error('No album images are available.');
  await openGallery(images, images[0], opener, true);
}

function slideshow(viewer, bar, size) {
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.hidden = size < 2;
  bar.append(toggle);
  let playing = size > 1, timer;
  function schedule() {
    clearTimeout(timer);
    toggle.textContent = playing ? 'Pause' : 'Play';
    if (playing) timer = setTimeout(() => viewer.goTo((viewer.currIndex + 1) % size), 5000);
  }
  function pause() {
    playing = false;
    schedule();
  }
  function visibility() {
    if (document.hidden) pause();
  }
  toggle.onclick = () => {
    playing = !playing;
    schedule();
  };
  viewer.on('change',schedule);
  viewer.on('close',pause);
  viewer.on('destroy',() => {
    clearTimeout(timer);
    document.removeEventListener('visibilitychange',visibility);
    window.removeEventListener('hashchange',leave);
  });
  const leave = () => viewer.close();
  document.addEventListener('visibilitychange',visibility);
  window.addEventListener('hashchange',leave);
  schedule();
}

export async function openGallery(items, selected, returnFocus, autoplay = false) {
  const {default: PhotoSwipe} = await import('./photoswipe/photoswipe.esm.min.js');
  if (!selected.img.isConnected) return;
  const opener = returnFocus || selected.link || selected.img;
  opener.focus({preventScroll: true});
  if (document.querySelector('.pswp')) return;
  const stamp = selected.group === 'Stamps';
  const seen = new Set([selected.src]);
  const slides = items.filter(item => {
    if (item === selected) return true;
    if (!item.img.getClientRects().length || item.group !== selected.group) return false;
    if (!stamp) return true;
    if (seen.has(item.src)) return false;
    seen.add(item.src);
    return true;
  });
  const viewer = new PhotoSwipe({
    dataSource: slides, index: slides.indexOf(selected), loop: false,
    preload: [0, 0], bgOpacity: 0.96, showHideAnimationType: 'none',
    padding: {top: 60, bottom: 92, left: 8, right: 8},
    secondaryZoomLevel: level => Math.min(2, level.fit * 2.5),
    errorMsg: 'Image unavailable. Close the viewer to return to the archive.'
  });

  // Neighboring slides can use their thumbnails. Only fetch the selected full image.
  viewer.on('contentLoadImage', event => {
    if (!event.content.slide?.isActive) event.preventDefault();
  });
  viewer.on('slideActivate', ({slide}) => {
    if (slide.content.element && !slide.content.element.hasAttribute('src')) {
      slide.content.loadImage(false);
    }
  });
  viewer.on('loadComplete', ({content, slide, isError}) => {
    if (isError || !content.element?.naturalWidth) return;
    // Thumbnails can be cropped or downscaled. Fit using the decoded image dimensions.
    slide.width = content.width = content.data.width = content.element.naturalWidth;
    slide.height = content.height = content.data.height = content.element.naturalHeight;
    slide.resize();
  });

  viewer.on('loadError', ({content, slide}) => {
    const item = content.data;
    if (!item.msrc || item.src === item.msrc) return;
    item.src = item.msrc;
    item.alt = 'Thumbnail only · ' + item.alt;
    viewer.refreshSlideContent(slide.index);
  });
  viewer.on('uiRegister', () => {
    viewer.ui.registerElement({
      name: 'archive', order: 9, appendTo: 'root', isButton: false,
      onInit(bar) {
        const caption = document.createElement('span');
        caption.setAttribute('aria-live', 'polite');
        const action = document.createElement('a');
        const organize = document.createElement('button');
        organize.type = 'button';
        organize.textContent = 'Organize';
        bar.append(caption, action, organize);
        if (autoplay) {
          bar.classList.add('ks-playback');
          slideshow(viewer,bar,slides.length);
        }
        const updateMark = () => {
          const item = slides[viewer.currIndex];
          const personal = window.KeepsakePersonal;
          if (!personal || !item) return;
          const flags = personal.marks(personal.sources(item.link, sourcePage(item)));
          organize.textContent = flags.length ? (flags[0].startsWith('★') ? '★ Organize' : '✓ Organize') : 'Organize';
          organize.title = flags.join(' · ');
          organize.setAttribute('aria-label', ['Organize', ...flags].join(' · '));
        };
        document.addEventListener('ks-badges', updateMark);
        viewer.on('destroy', () => document.removeEventListener('ks-badges', updateMark));
        viewer.on('change', () => {
          const item = slides[viewer.currIndex];
          caption.textContent = autoplay ? (viewer.currIndex+1) + ' / ' + slides.length + ' · ' + item.alt : item.alt;
          caption.title = item.alt;
          const personal = window.KeepsakePersonal;
          const pages = personal?.sources(item.link, sourcePage(item)) || [];
          organize.hidden = autoplay || !pages.length;
          updateMark();
          action.hidden = pages.length > 1;
          organize.onclick = () => {
            viewer.on('destroy', () => setTimeout(() => {
              personal.organize(pages, () => openGallery(items, item, opener));
            }, 0));
            viewer.close();
          };
          action.href = item.detail || item.src;
          action.textContent = item.detail ? item.label : 'Open image';
        });
      }
    });
  });
  viewer.on('destroy', () => opener.focus({preventScroll: true}));
  viewer.init();
  if (autoplay && document.fullscreenEnabled && viewer.element?.requestFullscreen) {
    // The viewport overlay also works where native fullscreen is restricted.
    viewer.element.requestFullscreen().catch(() => {});
  }
  window.KeepsakePersonal?.refreshBadges();
}

// Only published, same-collection image routes may become slides.
function localMedia(value) {
  if (!value) return;
  let url;
  try { url = new URL(value, location.href); } catch { return; }
  if (url.origin === location.origin && /^\/view\/\d+\//.test(url.pathname) &&
      !url.search && !url.username && !url.password) return url;
}

function sourcePage(item) {
  const path = localMedia(item.src)?.pathname || '';
  const claim = path.match(/^(\/view\/\d+\/(?:primary\/|commercial\/)?)assets\/pay-code-\d+\/(claim-\d+)\//);
  if (claim) return claim[1] + 'redemptions/' + claim[2] + '/';
  if (item.detail) return item.detail;
  if (/^\/view\/\d+\/(?:primary\/|commercial\/)?(?:item|vouchers|pay-codes|redemptions)\/[^/]+\/$/.test(location.pathname)) {
    return location.pathname;
  }
}

function libraryEntry(link) {
  const img = link.querySelector('img');
  if (!img || !img.getClientRects().length) return;
  const tile = link.closest('article[data-kind]');
  const group = tile?.dataset.kind;
  const thumb = localMedia(img.src);
  const target = tile ? tile.querySelector('.usage:not([hidden]) a') : link;
  const detail = localMedia(target?.href);
  if (!thumb || !detail) return;
  const photo = thumb.pathname.replace(/\/thumbs\/([a-f0-9]{12}\.jpg)$/, '/previews/$1');
  const src = localMedia(link.dataset.full || link.dataset.media || photo);
  if (!src || !/\.(?:jpg|jpeg|png|webp)$/i.test(src.pathname)) return;
  const port = url => url.pathname.split('/')[2];
  const albumPreview = link.matches('#album-grid a[data-album-preview]');
  if (port(src) !== port(thumb) || (!tile && !albumPreview && port(detail) !== port(thumb))) return;
  const title = albumPreview ? link.querySelector('h2').textContent : tile ? img.alt : link.innerText.trim().replace(/\s+/g, ' ') || img.alt;
  const date = tile?.querySelector('.rider-body > small:last-of-type')?.textContent;
  const preview = group === 'Destinations' || group === 'Splashes' || src.pathname.includes('/previews/') ||
    (!group && src.pathname === thumb.pathname);
  const alt = [preview ? 'Preview' : '', title, group === 'Destinations' ? date : ''].filter(Boolean).join(' · ');
  return {img, link, group, alt, detail: detail.href, label: tile ? 'View Pay Code' : 'View record',
    src: src.href, msrc: thumb.href, width: img.naturalWidth || 1024, height: img.naturalHeight || 768};
}

// The timeline, personal collections and filters change after the initial page load.
if (!location.pathname.startsWith('/view/')) {
  const selector = 'main a[data-media], main .exhibits button.zoom[data-full]';
  function activate(event) {
    const trigger = event.target.closest(selector);
    if (!trigger || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    if (event.type === 'keydown') {
      if (trigger.tagName !== 'A' || event.key !== ' ' || event.repeat) return;
    } else if (event.button !== 0 || (trigger.tagName === 'A' && event.target.tagName !== 'IMG')) return;
    const items = Array.from(document.querySelectorAll(selector), libraryEntry).filter(Boolean);
    const selected = items.find(item => item.link === trigger);
    if (!selected) return;
    event.preventDefault();
    openGallery(items, selected);
  }
  document.addEventListener('click', activate);
  document.addEventListener('keydown', activate);
}
