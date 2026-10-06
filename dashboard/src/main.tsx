import { createRoot } from 'react-dom/client';
import App from './App';
import './theme.css';
import './app.css';

// No <StrictMode>: its double-mounted effects would open the (single-viewer) twin stream twice in development.
createRoot(document.getElementById('root')!).render(<App />);
