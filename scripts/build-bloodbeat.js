const fs = require('node:fs');
const path = require('node:path');
const esbuild = require('esbuild');

const projectRoot = path.resolve(__dirname, '..');
const sourcePath = path.join(
    projectRoot,
    'resources_app',
    'static',
    'portal',
    'bloodbeat-upload.entry.js',
);
const outputPath = path.join(
    projectRoot,
    'resources_app',
    'static',
    'portal',
    'bloodbeat-upload.js',
);
const source = fs.readFileSync(sourcePath, 'utf8');
const { code } = esbuild.transformSync(source, {
    format: 'iife',
    minify: true,
    target: 'es2020',
});
fs.writeFileSync(outputPath, code);
