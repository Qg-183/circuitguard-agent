var edaEsbuildExportName = (() => {
  const PANEL_ID = 'circuitguard_studio_panel';

  function activate(status, arg) {
    // Extension ready; menus trigger openPanel / quickAudit / closePanel / about
  }

  async function _openWithQuery(queryStr) {
    try {
      if (eda && eda.sys_IFrame && typeof eda.sys_IFrame.isIFrameAlreadyExist === 'function') {
        const exists = await eda.sys_IFrame.isIFrameAlreadyExist(PANEL_ID);
        if (exists) {
          if (queryStr) {
            await eda.sys_IFrame.closeIFrame(PANEL_ID);
          } else {
            await eda.sys_IFrame.showIFrame(PANEL_ID);
            return;
          }
        }
      }
    } catch (_) {
      // Fall through to openIFrame
    }

    await eda.sys_IFrame.openIFrame('/iframe/index.html' + (queryStr || ''), 1040, 720, PANEL_ID, {
      title: 'CircuitGuard 芯盾 v2.0 · AI 原理图审查与原地修复',
      minimizeButton: true,
      maximizeButton: true,
      minimizeStyle: 'collapsed',
      grayscaleMask: false,
    });
  }

  async function openPanel() {
    await _openWithQuery('');
  }

  async function quickAudit() {
    await _openWithQuery('?autoAudit=1');
  }

  async function closePanel() {
    try {
      if (eda && eda.sys_IFrame) {
        await eda.sys_IFrame.closeIFrame(PANEL_ID);
      }
    } catch (_) {
      // Ignore if already closed
    }
  }

  function about() {
    const msg =
      'CircuitGuard 芯盾 v2.0.0（嘉立创EDA专业版可链接内嵌插件）\n' +
      '支持一键体检当前原理图、缺陷画布定位、修改前逐项用户确认并在画布原地改错。\n\n' +
      '使用方式：\n' +
      '1. 双击运行项目目录中的 start_web.bat（或命令行运行 circuitguard web）\n' +
      '2. 在顶部菜单点击【CircuitGuard 芯盾 -> 打开审查与修复小窗口】或【一键体检当前原理图】。\n' +
      '3. 支持自定义本地或局域网后端地址，修改器件前会弹出明确确认清单。';
    if (eda && eda.sys_Dialog && typeof eda.sys_Dialog.showInformationMessage === 'function') {
      eda.sys_Dialog.showInformationMessage(msg, '关于 CircuitGuard 芯盾');
    } else if (eda && eda.sys_Message && typeof eda.sys_Message.showToastMessage === 'function') {
      eda.sys_Message.showToastMessage('CircuitGuard 芯盾 v2.0 — 请确保本地服务 http://127.0.0.1:8765 已启动', 'info');
    }
  }

  return {
    activate,
    openPanel,
    quickAudit,
    closePanel,
    about,
  };
})();
