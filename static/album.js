import justifiedLayout from './justified-layout/layout.js';

function measure(img) {
  // Only the small local album thumbnails are needed, never the original files.
  img.loading = 'eager';
  return new Promise(resolve => {
    const finish = () => resolve(img.naturalWidth / img.naturalHeight || 1);
    if (img.complete) finish();
    else {
      img.addEventListener('load', finish, {once: true});
      img.addEventListener('error', finish, {once: true});
    }
  });
}

export async function layout(group, density) {
  const cards = [...group.children];
  const ratios = await Promise.all(cards.map(card => measure(card.querySelector('img'))));
  for (const label of group.querySelectorAll('.tile span, .tile small')) {
    label.title = label.textContent;
  }
  const toolbar = document.createElement('div');
  toolbar.className = 'ks-density';
  toolbar.setAttribute('role', 'group');
  toolbar.setAttribute('aria-label', 'Photo layout');
  let compact = density === 'compact';
  let lastWidth = 0;

  function render(width) {
    if (width < 1) return;
    lastWidth = width;
    const mobile = width < 580;
    const gap = mobile ? 8 : 14;
    const caption = mobile ? 48 : 56;
    const target = compact ? (mobile ? 112 : 166) : (mobile ? 195 : 270);
    const geometry = justifiedLayout(ratios, {
      containerWidth: width, containerPadding: 0,
      boxSpacing: {horizontal: gap, vertical: gap + caption},
      targetRowHeight: Math.min(width, target), targetRowHeightTolerance: 0.22,
      showWidows: true
    });
    group.classList.add('ks-album');
    group.style.height = Math.ceil(geometry.containerHeight + caption) + 'px';
    geometry.boxes.forEach((box, index) => {
      const card = cards[index];
      Object.assign(card.style, {
        top: box.top + 'px', left: box.left + 'px',
        width: box.width + 'px', height: (box.height + caption) + 'px'
      });
      card.querySelector('img').style.height = box.height + 'px';
    });
  }

  for (const mode of ['Album', 'Compact']) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = mode;
    button.setAttribute('aria-pressed', String(compact === (mode === 'Compact')));
    button.onclick = () => {
      compact = mode === 'Compact';
      for (const option of toolbar.children) {
        option.setAttribute('aria-pressed', String(option === button));
      }
      render(group.clientWidth);
    };
    toolbar.append(button);
  }
  group.before(toolbar);
  render(group.clientWidth);
  new ResizeObserver(() => {
    if (group.clientWidth !== lastWidth) render(group.clientWidth);
  }).observe(group);
}
