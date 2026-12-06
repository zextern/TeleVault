/* â”€â”€ admin.js â€” Admin dashboard: stats, users, media, reports, categories â”€â”€ */

const AdminState = { tab: 'stats' };

async function renderAdminView() {
  if (!Auth.isAdmin()) { navigate('/'); showToast('Access denied.', 'error'); return; }

  const view = $('app-view');
  view.innerHTML = `
    <div class="feed-header">
      <h1 class="feed-title">âš™ï¸ Admin Panel</h1>
    </div>
    <div class="admin-layout">
      <nav class="admin-nav">
        ${['stats','users','media','reports','categories','channels','codes'].map(tab => `
          <button class="admin-nav-link ${AdminState.tab === tab ? 'active' : ''}" data-admin-tab="${tab}">
            ${tabIcon(tab)} ${tab.charAt(0).toUpperCase() + tab.slice(1)}
          </button>
        `).join('')}
      </nav>
      <div id="admin-content">
        <div class="load-more-wrap"><div class="spinner"></div></div>
      </div>
    </div>
  `;

  view.querySelectorAll('[data-admin-tab]').forEach(btn => {
    btn.addEventListener('click', () => {
      AdminState.tab = btn.dataset.adminTab;
      view.querySelectorAll('[data-admin-tab]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      loadAdminTab(AdminState.tab);
    });
  });

  loadAdminTab(AdminState.tab);
}

function tabIcon(tab) {
  const icons = {
    stats: 'ðŸ“Š', users: 'ðŸ‘¤', media: 'ðŸ–¼ï¸', reports: 'ðŸš©', categories: 'ðŸ·ï¸', channels: 'ðŸ“¡', codes: 'ðŸ”‘',
  };
  return icons[tab] || '';
}

async function loadAdminTab(tab) {
  const content = $('admin-content');
  content.innerHTML = `<div class="load-more-wrap"><div class="spinner"></div></div>`;
  try {
    switch (tab) {
      case 'stats':       await renderAdminStats(content); break;
      case 'users':       await renderAdminUsers(content); break;
      case 'media':       await renderAdminMedia(content); break;
      case 'reports':     await renderAdminReports(content); break;
      case 'categories':  await renderAdminCategories(content); break;
      case 'channels':    await renderAdminChannels(content); break;
      case 'codes':       await renderAdminCodes(content); break;
    }
  } catch (err) {
    content.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function renderAdminStats(el) {
  const stats = await api.adminStats();
  el.innerHTML = `
    <div class="stats-grid">
      ${stat('Total Users', stats.total_users)}
      ${stat('Paid Users', stats.paid_users, 'var(--amber-500)')}
      ${stat('Total Media', stats.total_media)}
      ${stat('Deleted Media', stats.deleted_media, 'var(--red-500)')}
      ${stat('Pending Reports', stats.pending_reports, 'var(--red-500)')}
    </div>
  `;
}

function stat(label, value, color = 'var(--text-100)') {
  return `
    <div class="stat-card">
      <div class="stat-card-label">${label}</div>
      <div class="stat-card-value" style="color:${color}">${(value ?? 0).toLocaleString()}</div>
    </div>
  `;
}

async function renderAdminUsers(el) {
  const res = await api.adminUsers(1);
  const users = res?.items || [];
  el.innerHTML = `
    <div class="data-table-wrap">
      <table class="data-table">
        <thead><tr>
          <th>ID</th><th>Username</th><th>Email</th><th>Role</th><th>Tier</th><th>Uploads</th><th>Joined</th><th>Actions</th>
        </tr></thead>
        <tbody>
          ${users.map(u => `
            <tr>
              <td>${u.id}</td>
              <td><strong>${escHtml(u.username)}</strong></td>
              <td>${escHtml(u.email)}</td>
              <td><span class="badge ${u.role === 'admin' ? 'badge-warning' : 'badge-neutral'}">${u.role}</span></td>
              <td><span class="badge ${u.tier === 'paid' ? 'badge-success' : 'badge-neutral'}">${u.tier}</span></td>
              <td>${u.upload_count}</td>
              <td>${timeAgo(u.created_at)}</td>
              <td>
                <button class="btn btn-ghost btn-sm user-promote-btn" data-uid="${u.id}" data-role="${u.role}" data-tier="${u.tier}">
                  ${u.tier === 'free' ? 'Make Paid' : 'Make Free'}
                </button>
                <button class="btn btn-danger btn-sm user-del-btn" data-uid="${u.id}" style="margin-left:4px">
                  Del
                </button>
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;

  el.querySelectorAll('.user-promote-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const newTier = btn.dataset.tier === 'free' ? 'paid' : 'free';
      try {
        await api.adminUpdateUser(parseInt(btn.dataset.uid), { tier: newTier });
        showToast('User tier updated.', 'success');
        loadAdminTab('users');
      } catch (err) { showToast(err.message, 'error'); }
    });
  });

  el.querySelectorAll('.user-del-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (!confirm('Permanently delete this user?')) return;
      try {
        await api.adminDeleteUser(parseInt(btn.dataset.uid));
        showToast('User deleted.', 'default');
        loadAdminTab('users');
      } catch (err) { showToast(err.message, 'error'); }
    });
  });
}

async function renderAdminMedia(el) {
  let showDeleted = false;
  let cats = [];
  try { cats = await api.getCategories(); } catch {}
  const catOptions = '<option value="">-- None --</option>' +
    cats.map(c => `<option value="${c.id}">${escHtml(c.name)}</option>`).join('');

  const render = async () => {
    const res = await api.adminMedia(1, showDeleted);
    const items = res?.items || [];
    el.innerHTML = `
      <div style="margin-bottom:16px;display:flex;gap:8px;align-items:center">
        <h2 style="flex:1;font-size:16px;font-weight:600">Media${showDeleted ? ' (deleted)' : ''}</h2>
        <button class="btn btn-ghost btn-sm" id="toggle-deleted-btn">${showDeleted ? 'Show Active' : 'Show Deleted'}</button>
      </div>
      <div class="data-table-wrap">
        <table class="data-table">
          <thead><tr><th>ID</th><th>Title</th><th>Category</th><th>Type</th><th>Likes</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${items.map(m => `
              <tr>
                <td>${m.id}</td>
                <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escHtml(m.title)}">${escHtml(m.title)}</td>
                <td>
                  <select class="form-input media-cat-select" data-mid="${m.id}" style="font-size:10px;padding:2px 4px;min-width:105px">
                    ${catOptions.replace(
                      'value="' + (m.category_id || '') + '"',
                      'value="' + (m.category_id || '') + '" selected'
                    )}
                  </select>
                </td>
                <td><span class="feed-card-type-badge badge-${m.file_type}" style="position:static">${m.file_type}</span></td>
                <td>${m.like_count}</td>
                <td><span class="badge ${m.is_deleted ? 'badge-danger' : 'badge-success'}">${m.is_deleted ? 'deleted' : 'active'}</span></td>
                <td>
                  ${m.is_deleted
                    ? `<button class="btn btn-ghost btn-sm media-restore-btn" data-mid="${m.id}">Restore</button>`
                    : `<button class="btn btn-danger btn-sm media-del-btn" data-mid="${m.id}">Delete</button>`
                  }
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;

    el.querySelectorAll('.media-cat-select').forEach(sel => {
      sel.addEventListener('change', async () => {
        const mid = parseInt(sel.dataset.mid);
        const catId = sel.value ? parseInt(sel.value) : null;
        try {
          await api.updateMedia(mid, { category_id: catId });
          if (typeof loadSidebar === 'function') loadSidebar();
          showToast('Photo category updated.', 'success');
        } catch (err) { showToast(err.message, 'error'); }
      });
    });

    $('toggle-deleted-btn').addEventListener('click', () => {
      showDeleted = !showDeleted;
      render();
    });

    el.querySelectorAll('.media-del-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        if (!confirm('Hard-delete this media from the server and Telegram?')) return;
        try {
          await api.adminDeleteMedia(parseInt(btn.dataset.mid));
          showToast('Media deleted.', 'default');
          render();
        } catch (err) { showToast(err.message, 'error'); }
      });
    });

    el.querySelectorAll('.media-restore-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        try {
          await api.adminRestoreMedia(parseInt(btn.dataset.mid));
          showToast('Media restored.', 'success');
          render();
        } catch (err) { showToast(err.message, 'error'); }
      });
    });
  };
  await render();
}

async function renderAdminReports(el) {
  const res = await api.adminReports(1);
  const reports = res?.items || [];
  el.innerHTML = `
    <div class="data-table-wrap">
      <table class="data-table">
        <thead><tr><th>ID</th><th>Media ID</th><th>Reporter</th><th>Reason</th><th>Reported</th><th>Actions</th></tr></thead>
        <tbody>
          ${reports.length
            ? reports.map(r => `
              <tr>
                <td>${r.id}</td>
                <td>${r.media_id}</td>
                <td>${r.reporter_id}</td>
                <td style="max-width:200px">${escHtml(r.reason || 'â€”')}</td>
                <td>${timeAgo(r.created_at)}</td>
                <td>
                  <button class="btn btn-ghost btn-sm report-resolve-btn" data-rid="${r.id}">Dismiss</button>
                  <button class="btn btn-danger btn-sm media-del-from-report-btn" data-mid="${r.media_id}" style="margin-left:4px">Del Media</button>
                </td>
              </tr>
            `).join('')
            : `<tr><td colspan="6" style="text-align:center;color:var(--text-400);padding:32px">No pending reports.</td></tr>`
          }
        </tbody>
      </table>
    </div>
  `;

  el.querySelectorAll('.report-resolve-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      try {
        await api.adminResolveReport(parseInt(btn.dataset.rid), { status: 'dismissed' });
        showToast('Report dismissed.', 'default');
        loadAdminTab('reports');
      } catch (err) { showToast(err.message, 'error'); }
    });
  });

  el.querySelectorAll('.media-del-from-report-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (!confirm('Delete this media? This cannot be undone.')) return;
      try {
        await api.adminDeleteMedia(parseInt(btn.dataset.mid));
        showToast('Media deleted.', 'default');
        loadAdminTab('reports');
      } catch (err) { showToast(err.message, 'error'); }
    });
  });
}

async function renderAdminCategories(el) {
  const cats = await api.getCategories();
  el.innerHTML = `
    <div style="margin-bottom:16px;display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <h2 style="flex:1;font-size:16px;font-weight:600">Categories &amp; Auto-Sort Rules</h2>
      <button id="cat-autosort-btn" class="btn btn-primary btn-sm">&#10024; Auto-Sort All Photos</button>
    </div>
    <div class="card" style="padding:12px;margin-bottom:16px">
      <div style="display:flex;gap:8px;align-items:flex-end;flex-wrap:wrap">
        <div class="form-group" style="min-width:140px;flex:1">
          <label class="form-label">Name</label>
          <input id="new-cat-name" class="form-input" type="text" placeholder="e.g. Space" />
        </div>
        <div class="form-group" style="width:76px">
          <label class="form-label">Icon</label>
          <input id="new-cat-icon" class="form-input" type="text" placeholder="🚀" />
        </div>
        <div class="form-group" style="min-width:220px;flex:2">
          <label class="form-label">Auto-Sort Keywords (comma-separated)</label>
          <input id="new-cat-keywords" class="form-input" type="text" placeholder="e.g. space, galaxy, nebula, nasa" />
        </div>
        <button id="new-cat-btn" class="btn btn-primary">+ Create Category</button>
      </div>
    </div>
    <div class="data-table-wrap">
      <table class="data-table">
        <thead><tr><th>ID</th><th>Icon</th><th>Name</th><th>Sorting Keywords / Description</th><th>Count</th><th>Actions</th></tr></thead>
        <tbody>
          ${cats.map(c => `
            <tr data-cat-id="${c.id}">
              <td>${c.id}</td>
              <td><input class="form-input cat-edit-icon" value="${escHtml(c.icon || '')}" style="width:48px;text-align:center;padding:2px 4px" /></td>
              <td><input class="form-input cat-edit-name" value="${escHtml(c.name || '')}" style="min-width:120px;padding:2px 6px" /></td>
              <td><input class="form-input cat-edit-desc" value="${escHtml(c.description || '')}" placeholder="comma-separated keywords..." style="min-width:200px;width:100%;padding:2px 6px" /></td>
              <td>${c.media_count || 0}</td>
              <td style="white-space:nowrap">
                <button class="btn btn-secondary btn-sm cat-save-btn">Save</button>
                <button class="btn btn-danger btn-sm cat-del-btn">Delete</button>
              </td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;

  $('cat-autosort-btn').addEventListener('click', async () => {
    const btn = $('cat-autosort-btn');
    btn.disabled = true; btn.textContent = 'Sorting...';
    try {
      const res = await api.autoSortMedia(false);
      showToast((res && res.message) || 'Photos sorted!', 'success');
      if (typeof loadSidebar === 'function') loadSidebar();
      loadAdminTab('categories');
    } catch (err) { showToast(err.message, 'error'); }
    finally { btn.disabled = false; btn.textContent = '✨ Auto-Sort All Photos'; }
  });

  $('new-cat-btn').addEventListener('click', async () => {
    const name = ($('new-cat-name') || {}).value?.trim();
    const icon = ($('new-cat-icon') || {}).value?.trim() || '';
    const description = ($('new-cat-keywords') || {}).value?.trim() || '';
    if (!name) { showToast('Enter a category name.', 'error'); return; }
    try {
      await api.adminCreateCategory({ name, icon, description });
      showToast('Category created!', 'success');
      if (typeof loadSidebar === 'function') loadSidebar();
      loadAdminTab('categories');
    } catch (err) { showToast(err.message, 'error'); }
  });

  el.querySelectorAll('.cat-save-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const row = btn.closest('tr');
      const cid = parseInt(row.dataset.catId);
      const name = row.querySelector('.cat-edit-name').value.trim();
      const icon = row.querySelector('.cat-edit-icon').value.trim();
      const description = row.querySelector('.cat-edit-desc').value.trim();
      if (!name) { showToast('Category name cannot be empty.', 'error'); return; }
      try {
        await api.adminUpdateCategory(cid, { name, icon, description });
        showToast('Category saved! Click Auto-Sort to re-apply rules.', 'success');
        if (typeof loadSidebar === 'function') loadSidebar();
      } catch (err) { showToast(err.message, 'error'); }
    });
  });

  el.querySelectorAll('.cat-del-btn').forEach(btn => {
    btn.addEventListener('click', async () => {
      const row = btn.closest('tr');
      const cid = parseInt(row.dataset.catId);
      const name = row.querySelector('.cat-edit-name').value.trim();
      if (!confirm('Delete category "' + name + '"? Photos in it will become uncategorized.')) return;
      try {
        await api.adminDeleteCategory(cid);
        showToast('Category deleted.', 'info');
        if (typeof loadSidebar === 'function') loadSidebar();
        loadAdminTab('categories');
      } catch (err) { showToast(err.message, 'error'); }
    });
  });
}

// â”€â”€ Access Codes â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
async function renderAdminCodes(container) {
  // Fetch user list so admin can pick who to issue to
  let users = [];
  try {
    const res = await api.adminUsers(1);
    users = res.items || [];
  } catch { /* non-fatal */ }

  container.innerHTML = `
    <div class="admin-section">
      <h2 class="admin-section-title">ðŸ”‘ Issue Access Code</h2>
      <p class="admin-section-desc">
        Generate a unique, cryptographically signed access code for a customer.
        <strong>The code is shown once and never stored â€” copy and give it directly to the customer.</strong>
      </p>

      <div class="admin-form-row">
        <div class="form-group" style="flex:2">
          <label class="form-label">Customer (User)</label>
          <select id="ac-user-id" class="form-input">
            <option value="">â€” select user â€”</option>
            ${users.map(u => `<option value="${u.id}">${escHtml(u.username)} (${escHtml(u.email)})</option>`).join('')}
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Tier</label>
          <select id="ac-tier" class="form-input">
            <option value="free">Free</option>
            <option value="paid" selected>Paid</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Valid (days)</label>
          <input id="ac-days" class="form-input" type="number" value="365" min="1" max="3650" />
        </div>
      </div>

      <button id="ac-issue-btn" class="btn btn-primary">Generate Code</button>

      <div id="ac-result" class="hidden" style="margin-top:var(--space-5)">
        <div class="alert alert-success" style="margin-bottom:var(--space-3)">
          âœ… Code generated. <strong>Copy it now â€” it will not be shown again.</strong>
        </div>
        <div style="position:relative">
          <textarea id="ac-code-box" class="form-input form-input--code"
            rows="4" readonly
            style="word-break:break-all;resize:none;cursor:text"
          ></textarea>
          <button id="ac-copy-btn" class="btn btn-ghost btn-sm"
            style="position:absolute;top:8px;right:8px">Copy</button>
        </div>
        <p id="ac-meta" class="form-hint" style="margin-top:var(--space-2)"></p>
      </div>
    </div>
  `;

  container.querySelector('#ac-issue-btn').addEventListener('click', async () => {
    const userId = container.querySelector('#ac-user-id').value;
    const tier   = container.querySelector('#ac-tier').value;
    const days   = parseInt(container.querySelector('#ac-days').value) || 365;

    if (!userId) { showToast('Select a user first.', 'error'); return; }

    const btn = container.querySelector('#ac-issue-btn');
    btn.disabled = true;
    btn.textContent = 'Generatingâ€¦';

    try {
      const res = await api.issueCode(parseInt(userId), tier, days);
      const resultEl = container.querySelector('#ac-result');
      const codeBox  = container.querySelector('#ac-code-box');
      const metaEl   = container.querySelector('#ac-meta');

      codeBox.value = res.code;
      metaEl.textContent =
        `User: ${res.username}  |  Tier: ${res.tier}  |  Expires in: ${res.expires_days} days`;
      resultEl.classList.remove('hidden');
      codeBox.select();

      container.querySelector('#ac-copy-btn').addEventListener('click', () => {
        navigator.clipboard.writeText(res.code).then(() => showToast('Code copied!', 'success'));
      });
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Generate Code';
    }
  });
}

