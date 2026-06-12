import { useEffect } from 'react';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { Sidebar } from './components/Sidebar';
import { LoadingScreen } from './components/LoadingScreen';
import { WelcomePage } from './pages/WelcomePage';
import { DiscussPage } from './pages/DiscussPage';
import { HistoryPage } from './pages/HistoryPage';
import { MemoryPage } from './pages/MemoryPage';
import { AgentsPage } from './pages/AgentsPage';
import { DashboardPage } from './pages/DashboardPage';
import { NotFoundPage } from './pages/NotFoundPage';
import { useConfigStore } from './stores';

export default function App() {
  const { isConfigured, fetchConfig, setConfigured } = useConfigStore();

  useEffect(() => {
    fetchConfig();
  }, [fetchConfig]);

  if (isConfigured === null) return <LoadingScreen />;
  if (!isConfigured) return <WelcomePage onConfigured={() => setConfigured(true)} />;

  return (
    <BrowserRouter>
      <div className="flex h-screen bg-slate-950">
        <Sidebar />
        <main className="flex-1 overflow-hidden">
          <Routes>
            <Route path="/" element={<DiscussPage onReconfigure={() => setConfigured(false)} />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/agents" element={<AgentsPage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/memory" element={<MemoryPage />} />
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}
