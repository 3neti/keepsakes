const config = document.querySelector('meta[name="ks-presentation"]');
const display = config && JSON.parse(config.content);
const layoutName = display?.layout || 'auto';
const enabled = name => !display || display.widgets.includes(name);
const PhotoSwipe = enabled('lightbox') && (await import('./photoswipe/photoswipe.esm.min.js')).default;

const root = location.pathname.match(/^\/view\/\d+\//)?.[0];

function local(url) {
  if (!url || !root) return null;
  const target = new URL(url, location.href);
  return target.origin === location.origin && target.pathname.startsWith(root) ? target : null;
}

// Keep a separate entry for every placement, even if two claims use the same file.
function entry(img) {
  const link = img.closest('a');
  const tile = img.closest('a.tile');
  const figure = img.closest('figure');
  let source, detail, label;
  if (link?.matches('.rx-stamp')) {
    source = link.href;
    detail = link.dataset.code;
    label = 'View Pay Code';
  } else if (tile) {
    if (tile.classList.contains('videos')) return;
    const id = local(tile.href)?.pathname.match(/\/item\/([a-f0-9]{12})\/$/)?.[1];
    if (!id) return;
    source = root + 'previews/' + id + '.jpg';
    detail = tile.href;
    label = 'View item';
  } else if (img.matches('.evidence-preview')) {
    source = img.closest('p')?.nextElementSibling?.querySelector('a[href]')?.href;
    const context = img.closest('li') || img.closest('p')?.previousElementSibling;
    detail = context?.querySelector('a[href*="pay-codes/"]')?.href;
    label = 'View Pay Code';
  } else if (link && (figure || img.closest('.detail'))) {
    source = link.href;
    detail = figure?.querySelector('a[href*="vouchers/"]')?.href;
    label = 'View voucher';
  } else return;
  const url = local(source);
  if (!url || !/\.(jpe?g|png|webp|gif|avif)$/i.test(url.pathname)) return;
  const alt = img.alt || figure?.classList[0] || 'Image';
  return {img, link, alt, src: url.href, msrc: local(img.src)?.href,
    detail: local(detail)?.href, label, width: img.naturalWidth || 1024, height: img.naturalHeight || 768};
}

function openGallery(items, selected) {
  const opener = selected.link || selected.img;
  opener.focus({preventScroll: true});
  const stamp = selected.link?.matches('.rx-stamp');
  const seen = new Set([selected.src]);
  const slides = items.filter(item => {
    if (item === selected) return true;
    if (!item.img.getClientRects().length || !!item.link?.matches('.rx-stamp') !== !!stamp) return false;
    if (!stamp) return true;
    if (seen.has(item.src)) return false;
    seen.add(item.src);
    return true;
  });
  const viewer = new PhotoSwipe({
    dataSource: slides, index: slides.indexOf(selected), loop: false,
    preload: [0, 0], bgOpacity: 0.96, showHideAnimationType: 'none',
    padding: {top: 60, bottom: 66, left: 8, right: 8},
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

  viewer.on('uiRegister', () => {
    viewer.ui.registerElement({
      name: 'archive', order: 9, appendTo: 'root', isButton: false,
      onInit(bar) {
        const caption = document.createElement('span');
        caption.setAttribute('aria-live', 'polite');
        const action = document.createElement('a');
        bar.append(caption, action);
        viewer.on('change', () => {
          const item = slides[viewer.currIndex];
          caption.textContent = item.alt;
          action.href = item.detail || item.src;
          action.textContent = item.detail ? item.label : 'Open image';
        });
      }
    });
  });
  viewer.on('destroy', () => opener.focus({preventScroll: true}));
  viewer.init();
}

const items = PhotoSwipe ? Array.from(document.querySelectorAll('article img'), entry).filter(Boolean) : [];
for (const item of items) {
  const {img, link} = item;
  img.classList.add('ks-zoom');
  img.title = 'Enlarge image';
  const tile = img.closest('a.tile');
  const trigger = link || img;
  if (!link) {
    img.tabIndex = 0;
    img.setAttribute('role', 'button');
    img.setAttribute('aria-label', 'Enlarge ' + item.alt);
  }
  trigger.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
    if (tile && event.target !== img && event.detail !== 0) return;
    event.preventDefault();
    openGallery(items, item);
  });
  if (!link) img.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (!event.repeat) openGallery(items, item);
    }
  });
}

// A mixed timeline, signature sheet or video section keeps its authored layout.
const albums = [...document.querySelectorAll('article .album')];
const group = albums.length === 1 && albums[0];
if (['auto', 'album'].includes(layoutName) && group && group.children.length && 'ResizeObserver' in window &&
    [...group.children].every(tile => tile.matches('a.tile.photos') && tile.querySelector('img'))) {
  import('./album.js').then(({layout}) => layout(group, display?.density)).catch(() => {
    // The original grid and image links work without the optional layout module.
  });
}

const article = document.querySelector('article.md-content__inner');
if (['auto', 'journal'].includes(layoutName) && article && article.querySelector('table, .evidence-preview, .tiles figure')) {
  import('./journal.js').then(({journal}) => journal(article, enabled));
}
