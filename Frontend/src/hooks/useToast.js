import { createContext, useContext } from 'react';

export const ToastContext = createContext({
  notify: () => {},
  success: () => {},
  error: () => {},
  info: () => {},
  warning: () => {},
});

export function useToast() {
  return useContext(ToastContext);
}
