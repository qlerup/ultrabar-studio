(() => {
  const menu = $('module-menu'), dialog = $('module-flash-dialog');
  const picker = $('module-flash-file'), start = $('module-flash-start');
  const status = $('module-flash-status'), bar = $('module-flash-progress');
  let selection, flashing = false, revision = 0;

  $('hardware-preview').addEventListener('contextmenu', event => {
    const card = event.target.closest('[data-layout-key]');
    const device = snapshot?.hardware?.devices?.find(d => d.serial === card?.dataset.layoutKey);
    if (!device || !['can', 'mesh'].includes(device.interface)) return;
    event.preventDefault();
    showHardwareSelection(device);
    selection = {serial: device.serial, device_id: snapshot.device_id, name: device.name, interface: device.interface};
    menu.showPopover();
    const bounds = card.getBoundingClientRect();
    menu.style.left = Math.max(0, Math.min(event.clientX || bounds.left, innerWidth - menu.offsetWidth)) + 'px';
    menu.style.top = Math.max(0, Math.min(event.clientY || bounds.bottom, innerHeight - menu.offsetHeight)) + 'px';
    $('module-flash-open').focus();
  });
  $('module-flash-open').onclick = async () => {
    menu.hidePopover();
    const id = ++revision;
    $('module-flash-target').textContent = selection.name + ' · ' + selection.serial;
    picker.value = '';
    picker.disabled = true;
    $('module-installed-version').textContent = 'Reading?';
    $('module-product-id').textContent = 'Reading?';
    $('module-info-connection').textContent = selection.interface.toUpperCase();
    status.textContent = '';
    start.disabled = true;
    bar.hidden = true;
    dialog.showModal();
    try {
      const query = new URLSearchParams({serial:selection.serial, device_id:selection.device_id});
      const info = await (await api('/api/modules/info?' + query)).json();
      if (id !== revision || !dialog.open) return;
      $('module-installed-version').textContent = info.firmware || 'Unavailable';
      $('module-product-id').textContent = Number.isInteger(info.product_id)
        ? '0x' + info.product_id.toString(16).toUpperCase().padStart(8, '0') : 'Unavailable';
      $('module-info-connection').textContent += info.online ? ' ? Online' : ' ? Offline';
      picker.disabled = !info.online;
      status.textContent = info.online ? 'Select the OTA .bin for this module.' : 'Connect the module to flash firmware.';
    } catch (error) {
      if (id !== revision || !dialog.open) return;
      $('module-installed-version').textContent = $('module-product-id').textContent = 'Unavailable';
      status.textContent = error.message;
    }
  };
  function form() {
    const data = new FormData();
    data.append('serial', selection.serial);
    data.append('device_id', selection.device_id);
    data.append('firmware', picker.files[0]);
    return data;
  }
  picker.onchange = async () => {
    const id = ++revision;
    start.disabled = true;
    if (!picker.files.length) return;
    try {
      const info = await (await api('/api/modules/firmware/inspect', {method:'POST', body:form()})).json();
      if (id !== revision) return;
      status.textContent = info.product + ' firmware file ? Version ' + info.version + ' (' + info.version_code + ') · ' + info.size
        + ' bytes. Keep CoreBAR and the module powered until the transfer finishes.';
      start.disabled = false;
    } catch (error) { if (id === revision) status.textContent = error.message; }
  };
  start.onclick = async () => {
    if (flashing || start.disabled) return;
    flashing = true;
    start.disabled = picker.disabled = $('module-flash-close').disabled = true;
    status.textContent = 'Starting module update…';
    bar.hidden = false;
    bar.removeAttribute('value');
    const timer = setInterval(async () => {
      try {
        const p = await (await api('/api/modules/firmware/progress')).json();
        if (flashing && p.serial === selection.serial) {
          bar.max = p.total;
          bar.value = p.sent;
          status.textContent = 'Flashing firmware · ' + Math.floor(100*p.sent/p.total) + '%';
        }
      } catch { /* The transfer request reports the final outcome. */ }
    }, 750);
    try {
      await api('/api/modules/firmware/flash', {method:'POST', body:form(), signal:null});
      status.textContent = 'Firmware transfer acknowledged by the module.';
    } catch (error) { status.textContent = error.message; }
    finally {
      clearInterval(timer);
      flashing = false;
      picker.disabled = $('module-flash-close').disabled = false;
      bar.hidden = true;
    }
  };
  dialog.addEventListener('cancel', event => { if (flashing) event.preventDefault(); });
  $('module-flash-close').onclick = () => dialog.close();
})();
