/* ── landing.js — homepage landing page for public Telegram discovery ── */

async function renderLandingView() {
  if (typeof feedObserver !== 'undefined' && feedObserver && typeof feedObserver.disconnect === 'function') {
    feedObserver.disconnect();
    feedObserver = null;
  }

  const appView = $('app-view');
  if (!appView) return;

  appView.innerHTML = `
    <section class="landing-shell">
      <section class="landing-hero card-paper">
        <div class="landing-hero-copy">
          <p class="landing-kicker">PUBLIC TELEGRAM IMAGE BOARD</p>
          <h1 class="landing-title">Scraped channel photos, arranged like a vintage pin wall.</h1>
          <p class="landing-copy">TeleVault brings public Telegram channel images into one homepage-first gallery. The landing page leads, while upload, search, collections, admin tools, and profiles stay available as secondary tools inside the app.</p>
          <div class="landing-actions">
            <a href="/discover" class="btn btn-primary" data-route="/discover">Open Gallery</a>
            <button class="btn btn-secondary" type="button" data-open-auth>Enter Access Code</button>
          </div>
          <div id="landing-stats" class="landing-stats">
            <div class="landing-stat loading"><span>Loading</span><strong>...</strong></div>
            <div class="landing-stat loading"><span>Channels</span><strong>...</strong></div>
            <div class="landing-stat loading"><span>Imports</span><strong>...</strong></div>
          </div>
        </div>
        <aside class="landing-bulletin">
          <div class="bulletin-stamp">ARCHIVE EDITION</div>
          <h2>How it works</h2>
          <ol class="landing-steps">
            <li>Add a public Telegram channel from the admin tools.</li>
            <li>Run sync to scrape its image history into TeleVault.</li>
            <li>Browse the imported board from this homepage or the full gallery.</li>
          </ol>
          <div class="landing-mini-actions">
            <a href="/popular" class="mini-link" data-route="/popular">See popular pins</a>
            <a href="/trending" class="mini-link" data-route="/trending">See trending board</a>
          </div>
        </aside>
      </section>

      <section class="landing-strip card-paper">
        <div class="landing-section-head">
          <div>
            <p class="landing-eyebrow">Curated sources</p>
            <h2>Public channels on the wall</h2>
          </div>
          <a href="/discover" class="mini-link" data-route="/discover">Browse all images</a>
        </div>
        <div id="landing-channels" class="landing-channel-grid"></div>
      </section>

      <section class="landing-showcase card-paper">
        <div class="landing-section-head">
          <div>
            <p class="landing-eyebrow">Front page gallery</p>
            <h2>Pinterest-style latest imports</h2>
          </div>
          <div class="landing-showcase-links">
            <a href="/discover" class="mini-link" data-route="/discover">Latest</a>
            <a href="/trending" class="mini-link" data-route="/trending">Trending</a>
            <a href="/popular" class="mini-link" data-route="/popular">Popular</a>
          </div>
        </div>
        <div id="landing-showcase-grid" class="feed-grid landing-showcase-grid"></div>
      </section>

      <section class="landing-secondary-grid">
        <article class="card-paper landing-note">
          <p class="landing-eyebrow">Secondary tools</p>
          <h3>The rest of the platform stays intact</h3>
          <p>Search, uploads, bookmarks, folders, collections, media lightbox, and admin actions are still available. They just sit behind the homepage instead of competing with it.</p>
        </article>
        <article class="card-paper landing-note">
          <p class="landing-eyebrow">Old-school UI</p>
          <h3>Vintage layout, not modern glass</h3>
          <p>The homepage uses paper cards, notice-board labels, archive stamps, and dense masonry to give the app a nostalgic web-catalog feel.</p>
        </article>
      </section>
    </section>
  `;

  try {
    const [latest, channels] = await Promise.all([
      api.latest(1, 30),
      apiFetch('/channels').catch(() => []),
    ]);

    renderLandingStats(latest, channels);
    renderLandingChannels(channels);
    renderLandingShowcase(latest?.items || []);
  } catch (err) {
    const showcase = $('landing-showcase-grid');
    if (showcase) {
      showcase.innerHTML = `<div class="empty-state"><div class="empty-state-icon">📡</div><h3>Showcase unavailable</h3><p>${escHtml(err.message || 'Unable to load public channel images right now.')}</p></div>`;
    }
  }
}

function renderLandingStats(latest, channels) {
  const statsEl = $('landing-stats');
  if (!statsEl) return;

  const totalImages = latest?.total || latest?.items?.length || 0;
  const channelCount = Array.isArray(channels) ? channels.length : 0;
  const importedCount = (channels || []).reduce((sum, ch) => sum + (ch.image_count || 0), 0);

  statsEl.innerHTML = `
    <div class="landing-stat"><span>Images</span><strong>${formatNumber(totalImages)}</strong></div>
    <div class="landing-stat"><span>Channels</span><strong>${formatNumber(channelCount)}</strong></div>
    <div class="landing-stat"><span>Imported</span><strong>${formatNumber(importedCount)}</strong></div>
  `;
}

function renderLandingChannels(channels) {
  const wrap = $('landing-channels');
  if (!wrap) return;

  const ranked = [...(channels || [])].sort((a, b) => (b.image_count || 0) - (a.image_count || 0)).slice(0, 6);
  if (!ranked.length) {
    wrap.innerHTML = `
      <div class="empty-state landing-empty-inline">
        <div class="empty-state-icon">📰</div>
        <h3>No synced public channels yet</h3>
        <p>Add a channel in admin, run sync, and the homepage board will fill automatically.</p>
      </div>
    `;
    return;
  }

  wrap.innerHTML = ranked.map(ch => `
    <article class="landing-channel-card">
      <div class="landing-channel-top">
        <p class="landing-channel-handle">@${escHtml(ch.username)}</p>
        <span class="landing-channel-count">${formatNumber(ch.image_count || 0)} pins</span>
      </div>
      <h3>${escHtml(ch.title || ch.username)}</h3>
      <p>${escHtml(ch.description || 'Public Telegram source ready for image discovery.')}</p>
      <div class="landing-channel-meta">
        <span>${ch.member_count ? `${formatNumber(ch.member_count)} followers` : 'Public channel'}</span>
        <button class="btn btn-secondary" type="button" onclick="openChannelShowcase(${ch.id})">Open board</button>
      </div>
    </article>
  `).join('');
}

function renderLandingShowcase(items) {
  const grid = $('landing-showcase-grid');
  if (!grid) return;

  if (!items.length) {
    grid.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">🖼️</div>
        <h3>No imported images yet</h3>
        <p>Sync a public Telegram channel to populate the front page gallery.</p>
      </div>
    `;
    return;
  }

  const frag = document.createDocumentFragment();
  items.forEach(item => {
    const div = document.createElement('div');
    div.innerHTML = mediaCardHtml(item);
    frag.appendChild(div.firstElementChild);
  });
  grid.innerHTML = '';
  grid.appendChild(frag);
  observeReveal(grid.querySelectorAll('.feed-card:not(.revealed)'));
  scheduleMasonry(grid);
}

window.addEventListener('resize', () => {
  if (!document.body.classList.contains('landing-mode')) return;
  const grid = $('landing-showcase-grid');
  if (grid && grid.children.length) masonryLayout(grid);
});
