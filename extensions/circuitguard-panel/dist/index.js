var edaEsbuildExportName = (() => {
  const PANEL_ID = 'circuitguard_studio_panel';

  function activate(status, arg) {
    // Extension ready; menus trigger openPanel / closePanel / about
  }

  async function openPanel() {
    try {
      if (eda && eda.sys_IFrame && typeof eda.sys_IFrame.isIFrameAlreadyExist === 'function') {
        const exists = await eda.sys_IFrame.isIFrameAlreadyExist(PANEL_ID);
        if (exists) {
          await eda.sys_IFrame.showIFrame(PANEL_ID);
          return;
        }
      }
    } catch (_) {
      // Fall through to openIFrame
    }

    await eda.sys_IFrame.openIFrame('/iframe/index.html', 1040, 720, PANEL_ID, {
      title: 'CircuitGuard 芯盾 · AI 原理图审查与修复',
      minimizeButton: true,
      maximizeButton: true,
      minimizeStyle: 'collapsed',
      grayscaleMask: false,
    });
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
      'CircuitGuard 芯盾 v1.0.0\n' +
      '跨芯片手册原理图深度审查与自动修复独立 Agent。\n\n' +
      '使用方式：\n' +
      '1. 双击运行项目目录中的 start_web.bat（或命令行运行 circuitguard web）\n' +
      '2. 在顶部菜单点击【CircuitGuard 芯盾 -> 打开审查与修复小窗口】即可在嘉立创EDA内直接使用。';
    if (eda && eda.sys_Dialog && typeof eda.sys_Dialog.showInformationMessage === 'function') {
      eda.sys_Dialog.showInformationMessage(msg, '关于 CircuitGuard 芯盾');
    } else if (eda && eda.sys_Message && typeof eda.sys_Message.showToastMessage === 'function') {
      eda.sys_Message.showToastMessage('CircuitGuard 芯盾 v1.0.0 — 请确保本地服务 http://127.0.0.1:8765 已启动', 'info');
    }
  }

  return {
    activate,
    openPanel,
    closePanel,
    about,
  };
})();
