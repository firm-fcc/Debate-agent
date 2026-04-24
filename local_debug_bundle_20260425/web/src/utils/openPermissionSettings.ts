/**
 * 尝试引导用户打开浏览器站点权限设置页面以重置被拒绝的权限。
 *
 * 浏览器安全策略禁止网页直接打开 chrome:// / edge:// 页面，
 * 因此先弹 confirm 告知用户，然后尝试 window.open；
 * 若被浏览器拦截，则将设置页 URL 复制到剪贴板并提示用户手动粘贴到地址栏。
 */
export function openPermissionSettings(permissionName: string): void {
  const origin = location.origin;

  const isEdge = navigator.userAgent.includes('Edg/');
  const isFirefox = navigator.userAgent.includes('Firefox/');

  let settingsUrl: string;
  if (isEdge) {
    settingsUrl = `edge://settings/content/siteDetails?site=${encodeURIComponent(origin)}`;
  } else if (isFirefox) {
    settingsUrl = 'about:preferences#privacy';
  } else {
    // Chrome and other Chromium-based browsers
    settingsUrl = `chrome://settings/content/siteDetails?site=${encodeURIComponent(origin)}`;
  }

  const ok = window.confirm(
    `${permissionName}权限已被浏览器永久禁止\n\n` +
    `需要在浏览器设置中手动将本站的${permissionName}权限改为"允许"或"询问"后才能重新使用\n\n` +
    `点击"确定"后将尝试打开设置页面，如果未能自动打开，请手动将以下地址粘贴到浏览器地址栏访问\n` +
    settingsUrl
  );

  if (!ok) {
    return;
  }

  // 尝试打开设置页面（大多数浏览器会静默拦截）
  const win = window.open(settingsUrl, '_blank');

  if (!win) {
    // 被拦截 — 复制 URL 到剪贴板
    void navigator.clipboard.writeText(settingsUrl).then(
      () => {
        window.alert(
          `浏览器阻止了自动打开设置页面\n\n` +
          `设置页地址已复制到剪贴板，请在新标签页的地址栏中粘贴访问\n` +
          settingsUrl
        );
      },
      () => {
        window.alert(
          `浏览器阻止了自动打开设置页面\n\n` +
          `请手动在新标签页地址栏中输入以下地址访问\n` +
          settingsUrl
        );
      }
    );
  }
}
