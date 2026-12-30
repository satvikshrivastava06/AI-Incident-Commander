import React from 'react'
import ReactDOM from 'react-dom/client'
import ObservabilityOverlay from './ObservabilityOverlay.jsx'

;(function () {
  function mount() {
    // Don't mount twice
    if (document.getElementById('obs-widget-root')) return

    const container = document.createElement('div')
    container.id = 'obs-widget-root'
    // Completely isolated - no interference with host app
    Object.assign(container.style, {
      position: 'fixed',
      top: '0',
      left: '0',
      width: '0',
      height: '0',
      zIndex: '2147483647',
      pointerEvents: 'none',
      overflow: 'visible',
    })
    document.body.appendChild(container)

    try {
      ReactDOM.createRoot(container).render(
        React.createElement(ObservabilityOverlay, null)
      )
      console.log('[ObsWidget] ✓ mounted')
    } catch (e) {
      console.error('[ObsWidget] mount error:', e)
    }
  }

  // Wait for window load — fires after the host app's React also boots
  if (document.readyState === 'complete') {
    mount()
  } else {
    window.addEventListener('load', mount)
  }
})()
