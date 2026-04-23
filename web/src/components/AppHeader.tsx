import { NavLink } from 'react-router-dom';

import { useAppContext } from '../context/AppContext';
import styles from './AppHeader.module.css';

function formatEndpointLabel(baseUrl: string) {
  if (!baseUrl.trim()) {
    return '接口地址未填写';
  }

  try {
    const parsed = new URL(baseUrl);
    const suffix = parsed.pathname === '/' ? '' : parsed.pathname;

    return `接口：${parsed.hostname}${suffix}`;
  } catch {
    return `接口：${baseUrl}`;
  }
}

export function AppHeader() {
  const {
    state: { modelConfig }
  } = useAppContext();

  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <NavLink className={styles.brand} to="/">
          <div className={styles.brandMark}>
            <img className={styles.brandMarkImage} src="/logo.png" alt="" aria-hidden="true" />
          </div>
          <div>
            <div className={styles.brandName}>辩论智能体</div>
            <div className={styles.brandTagline}>模拟训练台</div>
          </div>
        </NavLink>

        <nav className={styles.nav}>
          <NavLink
            className={({ isActive }) => `${styles.navLink} ${isActive ? styles.navLinkActive : ''}`}
            end
            to="/"
          >
            首页
          </NavLink>
          <NavLink
            className={({ isActive }) => `${styles.navLink} ${isActive ? styles.navLinkActive : ''}`}
            to="/simulation"
          >
            全真模拟
          </NavLink>
        </nav>

        <div className={styles.modelSummary}>
          <span className={styles.modelSummaryLabel}>当前模型</span>
          <strong>{modelConfig.modelName || '未填写模型名称'}</strong>
          <span className={styles.modelEndpoint}>{formatEndpointLabel(modelConfig.baseUrl)}</span>
        </div>
      </div>
    </header>
  );
}
