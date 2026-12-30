import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

// jsdom has no layout: the charts need a size to be drawn
class Observer {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal("ResizeObserver", Observer);
Object.defineProperty(HTMLElement.prototype, "clientWidth", { value: 360 });
Object.defineProperty(HTMLElement.prototype, "clientHeight", { value: 190 });
window.scrollTo = () => {};
afterEach(cleanup);
