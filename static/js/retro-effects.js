/* =====================================================================
   RETRO EFFECTS - Cursor trails, click particles, and retro polish
   ===================================================================== */

(function() {
  'use strict';

  // ═══ CURSOR TRAIL EFFECT ═══════════════════════════════════════
  let cursorTrails = [];
  const maxTrails = 15;
  let lastTrailTime = 0;
  const trailDelay = 30; // ms between trail dots

  document.addEventListener('mousemove', function(e) {
    const now = Date.now();
    if (now - lastTrailTime < trailDelay) return;
    lastTrailTime = now;

    // Create trail dot
    const trail = document.createElement('div');
    trail.className = 'cursor-trail';
    trail.style.cssText = `
      position: fixed;
      left: ${e.clientX}px;
      top: ${e.clientY}px;
      width: 4px;
      height: 4px;
      background: #ff66cc;
      border-radius: 50%;
      pointer-events: none;
      z-index: 9999;
      box-shadow: 0 0 8px #ff66cc;
      animation: cursor-trail-fade 0.6s ease-out forwards;
    `;
    document.body.appendChild(trail);
    cursorTrails.push(trail);

    // Remove old trails
    if (cursorTrails.length > maxTrails) {
      const oldTrail = cursorTrails.shift();
      if (oldTrail && oldTrail.parentNode) {
        oldTrail.parentNode.removeChild(oldTrail);
      }
    }

    // Auto cleanup
    setTimeout(() => {
      if (trail.parentNode) {
        trail.parentNode.removeChild(trail);
      }
      const index = cursorTrails.indexOf(trail);
      if (index > -1) cursorTrails.splice(index, 1);
    }, 600);
  });

  // ═══ CLICK PARTICLE BURST ═══════════════════════════════════════
  document.addEventListener('click', function(e) {
    createClickBurst(e.clientX, e.clientY);
  });

  function createClickBurst(x, y) {
    const colors = ['#ff66cc', '#00ffff', '#ccff00', '#ffcc00'];
    const particleCount = 8;

    for (let i = 0; i < particleCount; i++) {
      const particle = document.createElement('div');
      const angle = (360 / particleCount) * i;
      const color = colors[Math.floor(Math.random() * colors.length)];
      
      particle.style.cssText = `
        position: fixed;
        left: ${x}px;
        top: ${y}px;
        width: 6px;
        height: 6px;
        background: ${color};
        border-radius: 50%;
        pointer-events: none;
        z-index: 9998;
        box-shadow: 0 0 10px ${color};
      `;
      
      document.body.appendChild(particle);

      // Animate particle
      const distance = 40 + Math.random() * 20;
      const radian = (angle * Math.PI) / 180;
      const targetX = x + Math.cos(radian) * distance;
      const targetY = y + Math.sin(radian) * distance;

      particle.animate([
        { 
          transform: 'translate(-50%, -50%) scale(1)',
          opacity: 1 
        },
        { 
          transform: `translate(${targetX - x}px, ${targetY - y}px) scale(0)`,
          opacity: 0 
        }
      ], {
        duration: 500,
        easing: 'cubic-bezier(0.34, 1.56, 0.64, 1)'
      });

      setTimeout(() => {
        if (particle.parentNode) {
          particle.parentNode.removeChild(particle);
        }
      }, 500);
    }

    // Create expanding ring
    const ring = document.createElement('div');
    ring.style.cssText = `
      position: fixed;
      left: ${x}px;
      top: ${y}px;
      width: 10px;
      height: 10px;
      border: 2px solid #ff66cc;
      border-radius: 50%;
      pointer-events: none;
      z-index: 9997;
      transform: translate(-50%, -50%);
    `;
    document.body.appendChild(ring);

    ring.animate([
      { 
        width: '10px',
        height: '10px',
        opacity: 1,
        borderWidth: '2px'
      },
      { 
        width: '80px',
        height: '80px',
        opacity: 0,
        borderWidth: '0px'
      }
    ], {
      duration: 600,
      easing: 'ease-out'
    });

    setTimeout(() => {
      if (ring.parentNode) {
        ring.parentNode.removeChild(ring);
      }
    }, 600);
  }

  // ═══ ADD CSS ANIMATIONS ══════════════════════════════════════════
  const style = document.createElement('style');
  style.textContent = `
    @keyframes cursor-trail-fade {
      0% {
        transform: translate(-50%, -50%) scale(1);
        opacity: 1;
      }
      100% {
        transform: translate(-50%, -50%) scale(0.3);
        opacity: 0;
      }
    }

    /* Disable effects on mobile */
    @media (max-width: 768px) {
      .cursor-trail {
        display: none !important;
      }
    }
  `;
  document.head.appendChild(style);

  // ═══ BUTTON PRESS FEEDBACK ═══════════════════════════════════════
  document.addEventListener('click', function(e) {
    const target = e.target.closest('button, .btn, .win-button, .feed-card');
    if (!target) return;

    // Add press effect class
    target.classList.add('btn-pressed');
    setTimeout(() => {
      target.classList.remove('btn-pressed');
    }, 200);

    // Play retro beep sound effect (CSS-only vibration alternative)
    if (navigator.vibrate) {
      navigator.vibrate(10);
    }
  });

  // ═══ RETRO SCREEN SHAKE ON SPECIAL ACTIONS ══════════════════════
  function shakeScreen() {
    const appShell = document.querySelector('.app-shell');
    if (!appShell) return;

    appShell.style.animation = 'screen-shake 0.5s ease';
    setTimeout(() => {
      appShell.style.animation = '';
    }, 500);
  }

  // Add screen shake animation
  const shakeStyle = document.createElement('style');
  shakeStyle.textContent = `
    @keyframes screen-shake {
      0%, 100% { transform: translateX(0); }
      10%, 30%, 50%, 70%, 90% { transform: translateX(-2px); }
      20%, 40%, 60%, 80% { transform: translateX(2px); }
    }
  `;
  document.head.appendChild(shakeStyle);

  // ═══ FLOATING NUMBERS ON COUNT UPDATES ══════════════════════════
  function createFloatingNumber(element, value) {
    const rect = element.getBoundingClientRect();
    const floater = document.createElement('div');
    floater.textContent = '+' + value;
    floater.style.cssText = `
      position: fixed;
      left: ${rect.left + rect.width / 2}px;
      top: ${rect.top}px;
      color: #ccff00;
      font-family: "Press Start 2P", monospace;
      font-size: 0.7rem;
      pointer-events: none;
      z-index: 9999;
      text-shadow: 0 0 10px #ccff00;
      transform: translate(-50%, -50%);
    `;
    document.body.appendChild(floater);

    floater.animate([
      { 
        transform: 'translate(-50%, -50%) scale(1)',
        opacity: 1 
      },
      { 
        transform: 'translate(-50%, -100px) scale(1.5)',
        opacity: 0 
      }
    ], {
      duration: 1000,
      easing: 'ease-out'
    });

    setTimeout(() => {
      if (floater.parentNode) {
        floater.parentNode.removeChild(floater);
      }
    }, 1000);
  }

  // ═══ RETRO ACHIEVEMENT POPUP ═════════════════════════════════════
  window.showRetroAchievement = function(title, message) {
    const achievement = document.createElement('div');
    achievement.style.cssText = `
      position: fixed;
      top: 80px;
      right: -350px;
      width: 320px;
      padding: 12px;
      background: #c0c0c0;
      border: 3px outset #dfdfdf;
      box-shadow: 4px 4px 0 #000;
      z-index: 10000;
      font-family: "VT323", monospace;
      transition: right 0.5s cubic-bezier(0.34, 1.56, 0.64, 1);
    `;
    
    const header = document.createElement('div');
    header.style.cssText = "background: linear-gradient(90deg, #000080, #1084d0); color: #fff; padding: 4px 8px; margin: -12px -12px 8px -12px; font-family: 'Press Start 2P', monospace; font-size: 0.5rem;";
    header.textContent = '★ ACHIEVEMENT UNLOCKED ★';

    const titleEl = document.createElement('div');
    titleEl.style.cssText = 'font-size: 1.1rem; color: #000; font-weight: bold; margin-bottom: 4px;';
    titleEl.textContent = String(title ?? '');

    const msgEl = document.createElement('div');
    msgEl.style.cssText = 'font-size: 0.95rem; color: #333;';
    msgEl.textContent = String(message ?? '');

    achievement.appendChild(header);
    achievement.appendChild(titleEl);
    achievement.appendChild(msgEl);
    
    document.body.appendChild(achievement);

    // Slide in
    setTimeout(() => {
      achievement.style.right = '20px';
    }, 100);

    // Slide out
    setTimeout(() => {
      achievement.style.right = '-350px';
      setTimeout(() => {
        if (achievement.parentNode) {
          achievement.parentNode.removeChild(achievement);
        }
      }, 500);
    }, 4000);
  };

  // ═══ CONSOLE EASTER EGG ══════════════════════════════════════════
  console.log('%c🎮 PIXEL_VAULT.exe 🎮', 'color: #ff66cc; font-size: 20px; font-weight: bold; text-shadow: 0 0 10px #ff66cc;');
  console.log('%cWelcome to the retro zone! Try the Konami code ⬆⬆⬇⬇⬅➡⬅➡BA', 'color: #00ffff; font-size: 12px;');
  console.log('%cMade with 💾 and nostalgia', 'color: #ccff00; font-size: 12px;');

  // ═══ EXPORT FUNCTIONS ════════════════════════════════════════════
  window.RetroEffects = {
    shakeScreen: shakeScreen,
    createFloatingNumber: createFloatingNumber,
    createClickBurst: createClickBurst
  };

})();
