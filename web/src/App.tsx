import { Navigate, Route, Routes, useLocation } from 'react-router-dom';

import { AppHeader } from './components/AppHeader';
import { HomePage } from './pages/HomePage';
import { ReportPage } from './pages/ReportPage';
import { SimulationPage } from './pages/SimulationPage';

function App() {
  const location = useLocation();
  const isSimulationRoute = location.pathname === '/simulation';

  return (
    <div className={`app-shell ${isSimulationRoute ? 'app-shellImmersive' : ''}`}>
      {!isSimulationRoute && <AppHeader />}
      <main className={`app-main ${isSimulationRoute ? 'app-mainFull' : ''}`}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/simulation" element={<SimulationPage />} />
          <Route path="/report" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default App;
