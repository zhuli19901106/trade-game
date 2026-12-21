import { createRoot } from 'react-dom/client';
import App from './App';
import { initA11yPrefs } from './lib/a11y';
import { initPerfMonitor } from './lib/perf';
import './styles.css';

initA11yPrefs();
initPerfMonitor();

const container = document.getElementById('root');
if (!container) {
  throw new Error('Root element #root not found');
}

createRoot(container).render(<App />);
