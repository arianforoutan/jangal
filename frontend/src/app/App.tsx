import React from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider, useAuth } from '../features/auth/AuthContext';
import { LoginPage } from '../features/auth/LoginPage';
import { AppLayout } from '../components/layout/AppLayout';
import { DashboardPage } from '../features/dashboard/DashboardPage';
import { MonitoringMapPage } from '../features/map/MonitoringMapPage';
import { ProjectsPage } from '../features/projects/ProjectsPage';
import { DatasetsPage } from '../features/datasets/DatasetsPage';
import { DatasetDetailPage } from '../features/datasets/DatasetDetailPage';
import { AnalysesPage } from '../features/analyses/AnalysesPage';
import { AnomaliesListPage } from '../features/anomalies/AnomaliesListPage';
import { AnomalyDetailPage } from '../features/anomalies/AnomalyDetailPage';
import { FieldVisitsPage } from '../features/visits/FieldVisitsPage';
import { ReportsPage } from '../features/reports/ReportsPage';
import { SatelliteCatalogPage } from '../features/satellite/SatelliteCatalogPage';
import { TimelinePage } from '../features/timeline/TimelinePage';
import { UsersAuditPage } from '../features/users/UsersAuditPage';
import { LoadingState } from '../components/ui/StateViews';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

const ProtectedRoute: React.FC<{ children: React.ReactNode; adminOnly?: boolean }> = ({
  children,
  adminOnly = false,
}) => {
  const { user, isLoading, isAdmin } = useAuth();
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center p-6 bg-stone-50">
        <LoadingState message="در حال بررسی نشست کاربری..." />
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  if (adminOnly && !isAdmin) {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
};

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <AppLayout />
                </ProtectedRoute>
              }
            >
              <Route index element={<Navigate to="/dashboard" replace />} />
              <Route path="dashboard" element={<DashboardPage />} />
              <Route path="map" element={<MonitoringMapPage />} />
              <Route path="projects" element={<ProjectsPage />} />
              <Route path="satellite" element={<SatelliteCatalogPage />} />
              <Route path="timeline" element={<TimelinePage />} />
              <Route path="datasets" element={<DatasetsPage />} />
              <Route path="datasets/:id" element={<DatasetDetailPage />} />
              <Route path="analyses" element={<AnalysesPage />} />
              <Route path="anomalies" element={<AnomaliesListPage />} />
              <Route path="anomalies/:id" element={<AnomalyDetailPage />} />
              <Route path="visits" element={<FieldVisitsPage />} />
              <Route path="reports" element={<ReportsPage />} />
              <Route
                path="users"
                element={
                  <ProtectedRoute adminOnly>
                    <UsersAuditPage />
                  </ProtectedRoute>
                }
              />
            </Route>
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
};
