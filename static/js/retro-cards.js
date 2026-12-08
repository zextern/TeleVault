/* retro-cards.js — single click flips card, double-click = fullscreen
   Uses po.py conventions: .gallery-card.is-flipped
   Updates bottom status bar on flip.
   Does NOT touch po.py.
   -------------------------------------------------------------------- */
(function () {
  'use strict';

  var _flipped = null;   /* currently flipped .gallery-card */

  /* ── Parse item data from .feed-card wrapper ── */
  function _item(feedCard) {
    try { return JSON.parse(feedCard.dataset.item || '{}'); }
    catch (_) { return {}; }
  }

  /* ── Flip ── */
  function _flip(feedCard) {
    var gc = feedCard.querySelector('.gallery-card');
    if (!gc) return;

    /* Unflip previous */
    if (_flipped && _flipped !== gc) {
      _flipped.classList.remove('is-flipped');
      _hideStatusLink();
    }
    gc.classList.toggle('is-flipped');
    _flipped = gc.classList.contains('is-flipped') ? gc : null;

    if (_flipped) {
      var item = _item(feedCard);
      if (typeof window.onCardSelected === 'function') window.onCardSelected(item);
    } else {
      _hideStatusLink();
    }
  }

  function _hideStatusLink() {
    var el = document.getElementById('status-tg-link');
    if (el) el.style.display = 'none';
    if (typeof window.onCardSelected === 'function') window.onCardSelected(null);
  }

  /* ── Fullscreen ── */
  function openFullscreen(item) {
    var overlay = document.getElementById('fullscreen-overlay');
    var img     = document.getElementById('fullscreen-img');
    var title   = document.getElementById('fullscreen-title');
    var link    = document.getElementById('fullscreen-tg-link');
    if (!overlay || !img) return;

    img.onerror = function () {
      if (!img.dataset.fbTried && item.id) {
        img.dataset.fbTried = '1';
        img.src = '/api/media/' + item.id + '/download?fallback=1';
      }
    };
    delete img.dataset.fbTried;
    img.src = item.stream_url || (item.id ? ('/api/media/' + item.id + '/download') : '');
    img.alt = item.title || '';
    if (title) title.textContent = item.title || '';
    if (link) {
      if (item.telegramUrl) { link.href = item.telegramUrl; link.style.display = ''; }
      else link.style.display = 'none';
    }
    overlay.classList.add('active');
    document.body.classList.add('overlay-open');
    document.addEventListener('keydown', _escClose);
  }

  function closeFullscreen() {
    var overlay = document.getElementById('fullscreen-overlay');
    var img     = document.getElementById('fullscreen-img');
    if (overlay) overlay.classList.remove('active');
    if (img) img.src = '';
    document.body.classList.remove('overlay-open');
    document.removeEventListener('keydown', _escClose);
  }
  window.closeFullscreen = closeFullscreen;

  function _escClose(e) { if (e.key === 'Escape') closeFullscreen(); }

  /* Close overlay on backdrop click */
  var _overlay = document.getElementById('fullscreen-overlay');
  if (_overlay) {
    _overlay.addEventListener('click', function (e) {
      if (e.target === _overlay) closeFullscreen();
    });
  }

  /* ── Wire a single .feed-card ── */
  function _wireCard(feedCard) {
    if (feedCard.dataset.retroWired) return;
    feedCard.dataset.retroWired = '1';

    var _clickTimer = null;

    function reveal() {
      clearTimeout(_clickTimer);
      _clickTimer = null;
      var gc = feedCard.querySelector('.gallery-card');
      if (gc && gc.classList.contains('is-flipped')) {
        gc.classList.remove('is-flipped');
        _flipped = null;
        _hideStatusLink();
      }
      openFullscreen(_item(feedCard));
    }

    feedCard.addEventListener('dblclick', function (e) {
      if (e.target.closest('a')) return;
      var overlay = document.getElementById('fullscreen-overlay');
      if (overlay && !overlay.classList.contains('active')) reveal();
    });

    feedCard.addEventListener('click', function (e) {
      /* Don't intercept clicks on links (back-side "Open message" link) */
      if (e.target.closest('a')) return;

      if (_clickTimer) {
        /* Second click within 280ms → double-click → fullscreen */
        reveal();
      } else {
        _clickTimer = setTimeout(function () {
          _clickTimer = null;
          _flip(feedCard);
        }, 280);
      }
    });
  }

  /* ── Wire all unwired cards ── */
  function _wireAll() {
    document.querySelectorAll('.feed-card:not([data-retro-wired])').forEach(_wireCard);
  }
  window._wireNewCards = _wireAll;

  /* ── MutationObserver: auto-wire cards added later ── */
  var _mo = new MutationObserver(function (mutations) {
    mutations.forEach(function (m) {
      m.addedNodes.forEach(function (node) {
        if (node.nodeType !== 1) return;
        if (node.classList && node.classList.contains('feed-card')) {
          _wireCard(node);
        } else if (node.querySelectorAll) {
          node.querySelectorAll('.feed-card:not([data-retro-wired])').forEach(_wireCard);
        }
      });
    });
  });

  /* ── Init ── */
  function _init() {
    var root = document.getElementById('app-view') || document.body;
    _mo.observe(root, { childList: true, subtree: true });
    _wireAll();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _init);
  } else {
    _init();
  }

})();
