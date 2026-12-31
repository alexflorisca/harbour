const { invoke } = window.__TAURI__.core
const $ = (id) => document.getElementById(id)

const connect = (address) => invoke('connect', { address })

function ask() {
  $('unreachable').hidden = true
  $('setup').hidden = false
  $('address').select()
}

invoke('server').then(({ address, saved }) => {
  $('address').value = address
  $('where').textContent = address
  $('cancel').hidden = !saved
  $('retry').onclick = $('cancel').onclick = () => connect(address)
  if (saved && location.hash === '#unreachable') {
    $('unreachable').hidden = false
    $('retry').focus()
  } else ask()
})

$('change').onclick = ask
$('setup').onsubmit = (e) => {
  e.preventDefault()
  $('error').textContent = ''
  connect($('address').value).catch((message) => ($('error').textContent = message))
}
