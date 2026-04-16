import { NavLink } from 'react-router-dom';

import { useAppContext } from '../context/AppContext';
import styles from './AppHeader.module.css';

export function AppHeader() {
  const {
    state: { modelConfig }
  } = useAppContext();

  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <NavLink className={styles.brand} to="/">
          <div className={styles.brandMark}>DA</div>
          <div>
            <div className={styles.brandName}>Debate Agent</div>
            <div className={styles.brandTagline}>Simulation Console</div>
          </div>
        </NavLink>

        <nav className={styles.nav}>
          <NavLink
            className={({ isActive }) => `${styles.navLink} ${isActive ? styles.navLinkActive : ''}`}
            end
            to="/"
          >
            入口
          </NavLink>
          <NavLink
            className={({ isActive }) => `${styles.navLink} ${isActive ? styles.navLinkActive : ''}`}
            to="/simulation"
          >
            全真模拟
          </NavLink>
          <NavLink
            className={({ isActive }) => `${styles.navLink} ${isActive ? styles.navLinkActive : ''}`}
            to="/report"
          >
            战术分析
          </NavLink>
        </nav>

        <div className={styles.modelSummary}>
          <span className={styles.modelSummaryLabel}>当前模型</span>
          <strong>{modelConfig.modelName || '未配置'}</strong>
          <span>{modelConfig.providerName || 'Provider 未设置'}</span>
        </div>
      </div>
    </header>
  );
}
