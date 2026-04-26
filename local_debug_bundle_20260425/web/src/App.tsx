import { Navigate, Route, Routes, useLocation } from 'react-router-dom';

import { AppHeader } from './components/AppHeader';
import { HomePage } from './pages/HomePage';
import { ReportDebugPage } from './pages/ReportDebugPage';
import { SimulationPage } from './pages/SimulationPage';

function App() {
  const location = useLocation();
  const isSimulationRoute = location.pathname === '/simulation' || location.pathname === '/report-debug';

  return (
    <div className={`app-shell ${isSimulationRoute ? 'app-shellImmersive' : ''}`}>
      {!isSimulationRoute && <AppHeader />}
      <main className={`app-main ${isSimulationRoute ? 'app-mainFull' : ''}`}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/simulation" element={<SimulationPage />} />
          <Route path="/report-debug" element={<ReportDebugPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default App;
