import { useState } from "react";
import type { OfficerSession } from "./lib/api";
import { CaseLoginPage } from "./pages/CaseLoginPage";
import { IngestWizardPage } from "./pages/IngestWizardPage";
import { WorkbenchPage } from "./pages/WorkbenchPage";

export function App() {
  const [session, setSession] = useState<OfficerSession | null>(null);
  const [activeCaseId, setActiveCaseId] = useState<string | null>(null);

  const handleLogout = () => {
    setActiveCaseId(null);
    setSession(null);
  };

  if (!session) {
    return <CaseLoginPage onLoginSuccess={setSession} />;
  }

  if (!activeCaseId) {
    return (
      <IngestWizardPage
        session={session}
        onCaseReady={setActiveCaseId}
        onLogout={handleLogout}
      />
    );
  }

  return (
    <WorkbenchPage
      session={session}
      caseId={activeCaseId}
      onLogout={handleLogout}
    />
  );
}

export default App;
