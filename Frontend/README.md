# React + Vite

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

## API configuration

The frontend reads `VITE_API_URL` for API requests, file uploads/downloads, and job event streams. It defaults to `http://localhost:8000` for local development.

For the Vercel production deployment, set this environment variable in **Project Settings → Environment Variables**:

```env
VITE_API_URL=https://bookflow-ai-ucxt.onrender.com
```

Apply it to the Production environment (and Preview if needed), then redeploy. On Render, set `CORS_ORIGINS` to include `https://bookflow-ai-phi.vercel.app` alongside any local development origins.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and Oxlint's TypeScript related rules in your project.
