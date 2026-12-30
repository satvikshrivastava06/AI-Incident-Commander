import React from 'react'
import ReactDOM from 'react-dom/client'
import ObservabilityOverlay from './ObservabilityOverlay.jsx'

// Auto-initialize when script loads
(function initObservabilityWidget() {
  // Wait for DOM ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount)
  } else {
    mount()
  }

  function mount() {
    // Create container for the widget
    const container = document.createElement('div')
    container.id = 'observability-widget-root'
    container.style.position = 'fixed'
    container.style.zIndex = '999999'
    container.style.pointerEvents = 'none' // Allow clicks through when closed
    document.body.appendChild(container)

    // Mount React component
    const root = ReactDOM.createRoot(container)
    root.render(<ObservabilityOverlay />)

    console.log('[Observability Widget] Initialized successfully')
  }
})()

// Export for manual initialization if needed
export { ObservabilityOverlay as default }
