/* channels.js - Channel filter bar + Category sidebar + Admin channel management */
var _channels = [];
var _activeChannel = null;
var _categories = [];
var _activeCategory = null;
window._channels = _channels;
window._categories = _categories;

/* ══════════════════════════════════════════════════════════════════════
   Channel loading
   ══════════════════════════════════════════════════════════════════════ */
async function loadChannels() {
  try {
    var data = await apiFetch('/channels');
    _channels = Array.isArray(data) ? data : [];
    window._channels = _channels;
  } catch(e) {
    _channels = [];
    window._channels = [];
  }
  renderChannelBar();
}

/* ══════════════════════════════════════════════════════════════════════
   Category loading
   ══════════════════════════════════════════════════════════════════════ */
async function loadCategories() {
  try {
    var data = await apiFetch('/categories');
    _categories = Array.isArray(data) ? data : [];
    window._categories = _categories;
  } catch(e) {
    _categories = [];
    window._categories = [];
  }
  renderSidebarCategories();
}

function renderSidebarCategories() {
  var el = document.getElementById('sidebar-categories');
  if (!el) return;
  var mobilePicker = document.getElementById('mobile-category');
  mobilePicker.replaceChildren(new Option('All Photos', ''), ..._categories.map(function(cat) {
    return new Option(cat.slug === 'adult' ? 'Adult (NSFW)' : cat.name, cat.id);
  }));
  mobilePicker.value = _activeCategory || '';
  if (!_categories.length) {
    el.innerHTML = '<div style="padding:2px 8px;font-size:9px;color:#808080">No categories yet</div>';
    /* Zero out the pill */
    var pill = document.getElementById('sidebar-channel-count');
    if (pill) pill.textContent = '0';
    return;
  }

  var allBtn =
    '<button class="sidebar-link' + (!_activeCategory ? ' active' : '') + '"' +
    ' onclick="filterByCategory(null)">' +
      '<span class="cat-icon" style="color:#ffcc00">&#9632;</span> All Photos' +
    '</button>';

  var catBtns = _categories.map(function(cat) {
    var count = cat.media_count || 0;
    return '<button class="sidebar-link' + (_activeCategory === cat.id ? ' active' : '') + '"' +
      ' onclick="filterByCategory(' + cat.id + ')">' +
        '<span class="cat-icon">' + (cat.icon || '📁') + '</span> ' +
        '<span>' + (cat.slug === 'adult' ? 'Adult (NSFW)' : escHtml(cat.name)) + '</span>' +
        (count > 0
          ? '<span class="cat-count">' + count + '</span>'
          : '') +
    '</button>';
  }).join('');

  el.innerHTML = allBtn + catBtns;

  /* Keep count pill in sync */
  var pill = document.getElementById('sidebar-channel-count');
  if (pill) pill.textContent = _categories.length;

  /* Also sync AppState so populateUploadCategories() has fresh data */
  if (typeof AppState !== 'undefined') AppState.categories = _categories;
}

/* ══════════════════════════════════════════════════════════════════════
   Channel filter bar (top of gallery)
   ══════════════════════════════════════════════════════════════════════ */
function renderChannelBar() {
  var bar = document.getElementById('channel-filter-bar');
  if (!bar) return;

  var visibleChannels = _channels.filter(function(ch) {
    if ((ch.image_count || 0) <= 0) return false;
    if (_activeCategory && !(ch.category_counts || {})[_activeCategory]) return false;
    if (!_activeCategory && ch.category_name === 'Adult') return false;
    return true;
  });

  var categoryBar = document.getElementById('category-channel-bar');
  bar.classList.toggle('hidden', !!_activeCategory);
  categoryBar.classList.toggle('hidden', !_activeCategory);
  if (_activeCategory) {
    renderCategoryChannelChips(categoryBar, visibleChannels);
  } else {
    var picker = document.getElementById('channel-picker');
    var options = visibleChannels.map(function(ch) {
      return new Option('@' + ch.username + ' (' + ch.image_count + ')', ch.id);
    });
    options.unshift(new Option(options.length ? 'All Channels' : 'No synced channels', ''));
    picker.replaceChildren(...options);
    picker.value = _activeChannel || '';
    picker.disabled = visibleChannels.length === 0;
  }
  renderSidebarChannels(visibleChannels);
}

function renderCategoryChannelChips(bar, visibleChannels) {
  var allBtn = '<button class="channel-chip' + (!_activeChannel ? ' active' : '') + '" onclick="filterByChannel(null)">All Channels</button>';

  var chips = visibleChannels.map(function(ch) {
    return '<button class="channel-chip' + (_activeChannel === ch.id ? ' active' : '') + '" onclick="filterByChannel(' + ch.id + ')">' +
      '@' + escHtml(ch.username) +
      ' (' + ch.category_counts[_activeCategory] + ')' +
    '</button>';
  }).join('');

  bar.innerHTML = allBtn + chips +
    (visibleChannels.length === 0 ? '<span style="font-size:10px;color:#808080">No synced channels in this view</span>' : '');

}

function renderSidebarChannels(activeChannels) {
  var el = document.getElementById('sidebar-channels');
  if (!el) return;
  if (!activeChannels.length) {
    el.innerHTML = '<div style="padding:2px 8px;font-size:9px;color:#808080">No synced channels yet</div>';
    return;
  }
  el.innerHTML = activeChannels.map(function(ch) {
    return '<button class="sidebar-link' + (_activeChannel === ch.id ? ' active' : '') + '" onclick="filterByChannel(' + ch.id + ')">' +
      '<span style="color:#00ffff">&#9660;</span> @' + escHtml(ch.username) +
      (ch.image_count ? '<span class="cat-count">' + ch.image_count + '</span>' : '') +
    '</button>';
  }).join('');
}

/* ══════════════════════════════════════════════════════════════════════
   Filters
   ══════════════════════════════════════════════════════════════════════ */
function filterByChannel(channelId) {
  _activeChannel = channelId || null;
  renderChannelBar();
  if (typeof renderFeedView === 'function')
    renderFeedView(window._currentFeedTab || 'latest');
}

function filterByCategory(categoryId) {
  _activeCategory = categoryId || null;
  _activeChannel = null;  /* Reset channel filter when switching category */
  var cat = _activeCategory ? _categories.find(function(c) { return c.id === _activeCategory; }) : null;
  var newPath = cat ? ('/category/' + cat.slug) : '/';
  if (typeof AppState !== 'undefined') AppState.route = newPath;
  try { history.replaceState({ path: newPath }, '', newPath); } catch(_) {}
  renderSidebarCategories();
  renderChannelBar();
  if (typeof renderFeedView === 'function')
    renderFeedView(window._currentFeedTab || 'latest');
}

function setActiveCategory(categoryId) {
  _activeCategory = categoryId || null;
  _activeChannel = null;
  renderSidebarCategories();
  renderChannelBar();
}

function clearGalleryFilters() {
  _activeCategory = null;
  _activeChannel = null;
  renderSidebarCategories();
  renderChannelBar();
}
window.setActiveCategory = setActiveCategory;
window.clearGalleryFilters = clearGalleryFilters;

function getActiveChannelId() { return _activeChannel; }
function getActiveCategoryId() { return _activeCategory; }

/* ══════════════════════════════════════════════════════════════════════
   Sidebar loader (called from app.js)
   ══════════════════════════════════════════════════════════════════════ */
async function loadSidebar() {
  await Promise.all([loadChannels(), loadCategories()]);
}

/* ══════════════════════════════════════════════════════════════════════
   Admin channel management
   ══════════════════════════════════════════════════════════════════════ */
async function renderAdminChannels(container) {
  container.innerHTML = '<div class="load-more-wrap"><div class="spinner"></div></div>';
  try {
    var channels = await apiFetch('/channels');
    var cats = [];
    try { cats = await apiFetch('/categories'); } catch(_) {}

    var catOptions = '<option value="">-- Auto-Sort by Content --</option>' +
      cats.map(function(c) {
        return '<option value="' + c.id + '">' + escHtml(c.name) + '</option>';
      }).join('');

    var toolbarHtml =
      '<div style="display:flex;gap:8px;align-items:center;justify-content:space-between;margin-bottom:12px;flex-wrap:wrap">' +
        '<span style="font-size:12px;color:#333">Assign a channel to a category, or leave on <strong>Auto-Sort by Content</strong> to sort images automatically by caption/channel topic.</span>' +
        '<button class="btn btn-primary" onclick="autoSortChannelsAdmin(this)" style="font-size:11px">&#10024; Auto-Sort All Photos</button>' +
      '</div>';

    var listHtml = '';
    if (!channels.length) {
      listHtml = '<div class="empty-state"><div class="empty-state-icon">&#128225;</div><h3>No Channels</h3><p>Add a public Telegram channel below.</p></div>';
    } else {
      var rows = channels.map(function(ch) {
        return '<tr>' +
          '<td><strong>@'+escHtml(ch.username)+'</strong></td>' +
          '<td>'+escHtml(ch.title||ch.username)+'</td>' +
          '<td><select class="form-input" style="font-size:10px;padding:2px 4px;min-width:120px" onchange="updateChannelCategory('+ch.id+',this.value)">' +
            catOptions.replace(
              'value="' + (ch.category_id || '') + '"',
              'value="' + (ch.category_id || '') + '" selected'
            ) +
          '</select></td>' +
          '<td>'+(ch.image_count||0)+'</td>' +
          '<td>'+(ch.last_synced_at ? new Date(ch.last_synced_at).toLocaleDateString() : 'Never')+'</td>' +
          '<td style="white-space:nowrap">' +
            '<button class="btn btn-secondary" onclick="syncChannelAdmin('+ch.id+',this)" style="padding:3px 10px;font-size:11px">Sync</button>' +
            '<button class="btn" onclick="removeChannelAdmin('+ch.id+',\''+escHtml(ch.username)+'\',this,false)" style="padding:3px 10px;font-size:11px;color:#9b1c1c;border:1.5px solid #fca5a5;background:#fef2f2;margin-left:4px">Remove</button>' +
            '<button class="btn" onclick="removeChannelAdmin('+ch.id+',\''+escHtml(ch.username)+'\',this,true)" title="Remove channel &amp; hide all its photos" style="padding:3px 10px;font-size:11px;color:#fff;border:1.5px solid #991b1b;background:#b91c1c;margin-left:4px">Purge</button>' +
          '</td>' +
        '</tr>';
      }).join('');
      listHtml = '<div class="table-wrap" style="margin-bottom:16px"><table><thead><tr><th>Username</th><th>Title</th><th>Category</th><th>Images</th><th>Last Sync</th><th>Actions</th></tr></thead><tbody>'+rows+'</tbody></table></div>';
    }

    container.innerHTML = toolbarHtml + listHtml +
      '<div class="card" style="padding:18px">' +
        '<h4 style="margin-bottom:10px">Add Public Telegram Channel</h4>' +
        '<div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap">' +
          '<div class="form-group" style="flex:1;min-width:180px">' +
            '<label class="form-label">Channel Username or t.me Link</label>' +
            '<input id="new-channel-input" class="form-input" type="text" placeholder="e.g. @channelname or https://t.me/channelname" />' +
          '</div>' +
          '<div class="form-group" style="min-width:150px">' +
            '<label class="form-label">Category</label>' +
            '<select id="new-channel-category" class="form-input" style="font-size:11px">' + catOptions + '</select>' +
          '</div>' +
          '<button class="btn btn-primary" onclick="addChannelAdmin()">Add &amp; Sync</button>' +
        '</div>' +
        '<p class="form-hint" style="margin-top:6px">Channel must be public. Images will stream directly from Telegram and sort into categories automatically.</p>' +
      '</div>';
  } catch(err) {
    container.innerHTML = '<div class="alert alert-error">'+escHtml(err.message)+'</div>';
  }
}

async function addChannelAdmin() {
  var input = document.getElementById('new-channel-input');
  var catSel = document.getElementById('new-channel-category');
  var raw = input ? input.value.trim() : '';
  if (!raw) { showToast('Enter a channel username or t.me link', 'error'); return; }
  var catId = catSel && catSel.value ? parseInt(catSel.value) : null;
  try {
    var res = await apiFetch('/channels/admin', { method:'POST', body: JSON.stringify({username:raw, category_id:catId}) });
    showToast((res && res.message) || 'Channel added & syncing started!', 'success');
    if (input) input.value = '';
    var c = document.getElementById('admin-content') || document.getElementById('admin-channels-container');
    if (c) await renderAdminChannels(c);
    await loadSidebar();
    setTimeout(function() { loadSidebar(); }, 4000);
  } catch(err) { showToast(err.message, 'error'); }
}

async function updateChannelCategory(channelId, categoryId) {
  try {
    var catVal = categoryId ? parseInt(categoryId) : null;
    await api.updateChannel(channelId, { category_id: catVal });
    await loadSidebar();
    showToast('Channel & its photos updated!', 'success');
  } catch(err) { showToast(err.message, 'error'); }
}

async function autoSortChannelsAdmin(btn) {
  if (btn) { btn.disabled = true; btn.textContent = 'Sorting...'; }
  try {
    var res = await api.autoSortMedia(false);
    await loadSidebar();
    var c = document.getElementById('admin-content');
    if (c) await renderAdminChannels(c);
    showToast((res && res.message) || 'Photos sorted into categories!', 'success');
  } catch(err) { showToast(err.message, 'error'); }
  finally { if (btn) { btn.disabled = false; btn.textContent = '✨ Auto-Sort All Photos'; } }
}
window.autoSortChannelsAdmin = autoSortChannelsAdmin;

async function syncChannelAdmin(channelId, btn) {
  btn.disabled = true; btn.textContent = 'Syncing...';
  try {
    var res = await apiFetch('/channels/admin/'+channelId+'/sync', {method:'POST'});
    showToast((res && res.message) || 'Sync started!', 'success');
    setTimeout(async function() {
      await loadChannels();
      if (typeof renderFeedView==='function') renderFeedView(window._currentFeedTab||'latest');
    }, 3000);
  } catch(err) { showToast(err.message, 'error'); }
  finally { btn.disabled=false; btn.textContent='Sync'; }
}

async function removeChannelAdmin(channelId, username, btn, purgeMedia) {
  var msg = purgeMedia
    ? 'Remove @'+username+' AND hide all photos imported from it?'
    : 'Remove channel @'+username+'? Imported images will remain.';
  if (!confirm(msg)) return;
  try {
    await api.deleteChannel(channelId, !!purgeMedia);
    showToast(purgeMedia ? 'Channel @'+username+' & its photos removed.' : 'Channel @'+username+' removed.', 'success');
    _channels = _channels.filter(function(c){return c.id!==channelId;});
    window._channels = _channels;
    if (_activeChannel===channelId) filterByChannel(null);
    else await loadSidebar();
    var c = document.getElementById('admin-content') || document.getElementById('admin-channels-container');
    if (c) await renderAdminChannels(c);
  } catch(err) { showToast(err.message, 'error'); }
}
