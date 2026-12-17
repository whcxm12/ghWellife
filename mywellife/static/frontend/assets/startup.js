function showStartupFailure() {
  const pending = document.getElementById('startup-pending')
  const failure = document.getElementById('startup-failure')
  if (pending && failure) {
    pending.hidden = true
    failure.hidden = false
  }
}

window.addEventListener('error', event => {
  const source = event.target
  if (event instanceof ErrorEvent || (source instanceof HTMLScriptElement && source.type === 'module')) {
    showStartupFailure()
  }
}, true)
window.addEventListener('unhandledrejection', showStartupFailure)
