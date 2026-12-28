import {openGallery} from './media.js';
const config = document.querySelector('meta[name="ks-presentation"]');
const display = config && JSON.parse(config.content);
const layoutName = display?.layout || 'auto';
const enabled = name => !display || display.widgets.includes(name);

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
  let source, detail, label, group, caption;
  if (link?.matches('.rx-stamp')) {
    group = 'Stamps';
    source = link.href;
    detail = link.dataset.code;
    label = 'View Pay Code';
  } else if (img.dataset.riderPreview) {
    source = img.src;
    detail = img.dataset.code || link?.href;
    group = img.dataset.riderPreview;
    caption = img.alt + ' · Saved preview';
    label = 'View Pay Code';
  } else if (tile) {
    if (tile.classList.contains('videos')) return;
    const id = local(tile.href)?.pathname.match(/\/item\/([a-f0-9]{12})\/$/)?.[1];
    if (!id) return;
    source = root + 'previews/' + id + '.jpg';
    detail = tile.href;
    label = 'View item';
    caption = 'Preview · ' + (img.alt || tile.innerText.trim() || 'Photograph');
  } else if (img.matches('.evidence-preview')) {
    source = img.closest('p')?.nextElementSibling?.querySelector('a[href]')?.href;
    const context = img.closest('li') || img.closest('p')?.previousElementSibling;
    detail = context?.querySelector('a[href*="pay-codes/"]')?.href;
    label = 'View Pay Code';
  } else if (link && (figure || img.closest('.detail'))) {
    source = link.href;
    detail = figure?.querySelector('a[href*="vouchers/"]')?.href;
    label = 'View voucher';
    if (local(source)?.pathname.startsWith(root + 'previews/')) {
      caption = 'Preview · ' + (img.alt || document.title);
    }
  } else return;
  const url = local(source);
  if (!url || !/\.(jpe?g|png|webp|gif|avif)$/i.test(url.pathname)) return;
  const alt = caption || img.alt || figure?.classList[0] || 'Image';
  return {img, link, alt, group, src: url.href, msrc: local(img.src)?.href,
    detail: local(detail)?.href, label, width: img.naturalWidth || 1024, height: img.naturalHeight || 768};
}

const items = enabled('lightbox') ? Array.from(document.querySelectorAll('article img'), entry).filter(Boolean) : [];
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
    if ((tile || link?.matches('.rx-domain')) && event.target !== img && event.detail !== 0) return;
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
  import('./journal.js').then(async ({journal}) => {
    journal(article, enabled);
    if (root && display?.record && article.dataset.ksJournal) {
      const {recordDetail} = await import('./record.js');
      recordDetail(article, display.record, root);
    }
  });
}
