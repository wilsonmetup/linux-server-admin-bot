// The few parts of the Telegram SDK the Mini App uses; outside Telegram they are missing.
interface BackButton {
  show(): void;
  hide(): void;
  onClick(callback: () => void): void;
  offClick(callback: () => void): void;
}

export interface TelegramWebApp {
  initData: string;
  colorScheme: "light" | "dark";
  BackButton?: BackButton;
  ready(): void;
  expand(): void;
  close(): void;
  onEvent(event: "themeChanged", callback: () => void): void;
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TelegramWebApp };
  }
}

export const telegram = () => window.Telegram?.WebApp;

export function startTelegram() {
  const app = telegram();
  if (!app?.initData) return;
  const applyTheme = () => {
    document.documentElement.dataset.theme = app.colorScheme;
  };
  applyTheme();
  app.onEvent("themeChanged", applyTheme);
  app.ready();
  app.expand();
}
