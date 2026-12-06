import { defineConfig } from "vite";
export default defineConfig({root:"src",build:{outDir:"../dist",emptyOutDir:true},server:{port:5173,proxy:{"/api":{target:"http://localhost:5001",rewrite:path=>path.replace(/^\/api/,"")}}}});
