/** Demo controls only make sense while the app runs on mock services. */
export const demoControlsEnabled = import.meta.env.VITE_DEMO_CONTROLS !== 'false'
