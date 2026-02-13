# Progressive Web App (PWA) Documentation

## Overview

CrossCut Management has been enhanced with Progressive Web App (PWA) capabilities, enabling users to install the application on their devices and use it with offline functionality.

## Features Added

### 1. App Manifest (`greenacres/static/manifest.json`)
The manifest file provides metadata about the application:
- **App Name**: CrossCut Management
- **Short Name**: CrossCut
- **Theme Color**: #4B8B3B (primary green)
- **Background Color**: #F5F5F0 (light background)
- **Display Mode**: Standalone (runs like a native app)
- **Icons**: 192x192 and 512x512 PNG icons

### 2. Service Worker (`greenacres/static/sw.js`)
The service worker enables offline functionality and improved performance:
- **Cache Name**: `crosscut-v1`
- **Cached Assets**: Root page, CSS, images, and icons
- **Network Strategy**:
  - HTML pages: Network-first (with cache fallback)
  - Static assets: Cache-first (with network fallback)
- **Auto Cache Management**: Removes old caches on activation

### 3. PWA Icons
Two app icons have been created in `greenacres/static/icons/`:
- `icon-192x192.png` (192x192 pixels)
- `icon-512x512.png` (512x512 pixels)

Both icons feature the CrossCut branding with "CC" text on a green (#4B8B3B) background.

### 4. Base Template Updates
The `greenacres/templates/base.html` has been updated with:
- Viewport meta tag for responsive design
- Theme color meta tag for browser chrome
- Apple mobile web app meta tags
- Manifest link tag
- Apple touch icon link tag
- Service worker registration script

## Testing the PWA

### Chrome DevTools

1. **Open Chrome DevTools** (F12 or right-click → Inspect)
2. **Navigate to Application tab**
3. **Check Manifest**:
   - Left sidebar → Manifest
   - Verify all fields are populated correctly
   - Check that icons are loading
4. **Check Service Worker**:
   - Left sidebar → Service Workers
   - Verify the service worker is registered and active
   - Use "Update" to reload the service worker
   - Use "Unregister" to remove it if needed
5. **Check Storage**:
   - Left sidebar → Storage
   - View cached files under Cache Storage → crosscut-v1
6. **Run Lighthouse Audit**:
   - Click the Lighthouse tab
   - Select "Progressive Web App" category
   - Click "Analyze page load"
   - Review the PWA score and recommendations

### Firefox Developer Tools

1. **Open Developer Tools** (F12)
2. **Navigate to Application tab** (or Storage tab in older versions)
3. **Check Service Workers**:
   - Left sidebar → Service Workers
   - Verify registration
4. **Check Manifest**:
   - Left sidebar → Manifest
   - Verify configuration

## Installing the App

### Desktop (Chrome/Edge)

1. **Visit the application** in Chrome or Edge
2. **Look for the install icon** in the address bar (⊕ icon)
3. **Click the install icon** or use the browser menu:
   - Chrome: Menu → Install CrossCut Management
   - Edge: Menu → Apps → Install this site as an app
4. **Click "Install"** in the prompt
5. **App opens in standalone window** without browser UI
6. **Find app**:
   - Windows: Start Menu or Desktop
   - Mac: Applications folder or Launchpad
   - Linux: Applications menu

### Mobile (Android)

1. **Visit the application** in Chrome
2. **Wait for the install banner** to appear (may take a few seconds)
3. **Tap "Add to Home Screen"** or:
   - Tap the menu (⋮) → Add to Home Screen
4. **Confirm installation**
5. **App icon appears** on your home screen
6. **Tap icon** to launch the app in standalone mode

### Mobile (iOS/Safari)

1. **Visit the application** in Safari
2. **Tap the Share button** (square with arrow)
3. **Scroll down** and tap "Add to Home Screen"
4. **Edit name** if desired and tap "Add"
5. **App icon appears** on your home screen
6. **Tap icon** to launch the app

## Customizing the PWA

### Updating Icons

To replace the default icons with custom designs:

1. **Create new icons**:
   - 192x192 pixels for `icon-192x192.png`
   - 512x512 pixels for `icon-512x512.png`
   - Use PNG format with transparency or solid background
   - Ensure icons are recognizable at small sizes

2. **Replace files** in `greenacres/static/icons/`:
   ```bash
   cp your-192x192-icon.png greenacres/static/icons/icon-192x192.png
   cp your-512x512-icon.png greenacres/static/icons/icon-512x512.png
   ```

3. **Run collectstatic**:
   ```bash
   python manage.py collectstatic --no-input
   ```

4. **Clear browser cache** and reinstall the app

### Updating Manifest

To customize the app name, colors, or other settings:

1. **Edit** `greenacres/static/manifest.json`
2. **Update desired fields**:
   - `name`: Full application name (up to 45 characters)
   - `short_name`: Short name for home screen (up to 12 characters)
   - `description`: Brief description of the app
   - `theme_color`: Browser chrome color (hex color code)
   - `background_color`: Splash screen background (hex color code)
   - `start_url`: Initial URL when app launches
   - `display`: Display mode (standalone, fullscreen, minimal-ui, browser)

3. **Run collectstatic**:
   ```bash
   python manage.py collectstatic --no-input
   ```

4. **Clear browser cache** and reinstall the app

### Customizing Service Worker Cache Strategy

The service worker uses two strategies:

#### Network-First (for HTML pages)
```javascript
// Try network first, fallback to cache
try {
  const networkResponse = await fetch(request);
  cache.put(request, networkResponse.clone());
  return networkResponse;
} catch (error) {
  return caches.match(request);
}
```

#### Cache-First (for static assets)
```javascript
// Try cache first, fallback to network
const cachedResponse = await caches.match(request);
if (cachedResponse) {
  return cachedResponse;
}
return fetch(request);
```

To modify the cache strategy:

1. **Edit** `greenacres/static/sw.js`
2. **Update** the `urlsToCache` array to include/exclude assets
3. **Increment** the `VERSION` constant to force cache refresh (e.g., change `'1'` to `'2'`)
4. **Modify** fetch event handler logic as needed
5. **Run collectstatic**:
   ```bash
   python manage.py collectstatic --no-input
   ```
6. **Update the service worker** in browser DevTools or wait for automatic update

### Adding More Cached Assets

To cache additional resources:

1. **Edit** `greenacres/static/sw.js`
2. **Add URLs** to the `urlsToCache` array:
   ```javascript
   const urlsToCache = [
     '/',
     '/static/css/stylesheet.css',
     '/static/img/CrossCut_BG_Light.png',
     '/static/img/favicon.png',
     '/static/icons/icon-192x192.png',
     '/static/icons/icon-512x512.png',
     '/inventory/',  // Add more pages
     '/static/js/your-script.js'  // Add more assets
   ];
   ```

3. **Increment cache version**:
   ```javascript
   const VERSION = '2';  // Increment version
   ```

4. **Run collectstatic** and reload

## Deploying Static Files

After making any changes to PWA files (manifest, service worker, icons):

```bash
# Collect static files to STATIC_ROOT
python manage.py collectstatic --no-input

# Or use the inner manage.py for clarity
python greenacres/manage.py collectstatic --no-input
```

This command:
- Copies all static files to `greenacres/staticfiles/`
- Compresses files using WhiteNoise
- Generates manifest files for cache busting

## Troubleshooting

### Service Worker Not Registering

1. **Check browser console** for errors
2. **Verify HTTPS**: Service workers require HTTPS (except on localhost)
3. **Check file path**: Ensure `sw.js` is at the correct path
4. **Clear cache**: Hard refresh (Ctrl+Shift+R) or clear browser data
5. **Check MIME type**: Ensure server serves `sw.js` as `application/javascript`

### Manifest Not Loading

1. **Check browser console** for manifest errors
2. **Validate JSON**: Ensure `manifest.json` is valid JSON
3. **Check file path**: Verify manifest is accessible at `/static/manifest.json`
4. **Run collectstatic**: Ensure static files are collected
5. **Check MIME type**: Ensure server serves `.json` as `application/json`

### Icons Not Displaying

1. **Verify icon paths**: Check that icons exist at specified paths
2. **Check image format**: Ensure icons are valid PNG files
3. **Verify sizes**: Ensure icons are exactly 192x192 and 512x512 pixels
4. **Clear cache**: Uninstall and reinstall the app
5. **Check manifest**: Verify icon paths in manifest.json

### App Not Installing

1. **Check manifest**: Ensure all required fields are present
2. **Check service worker**: Verify it's registered and active
3. **Use HTTPS**: PWA installation requires HTTPS (except localhost)
4. **Check browser support**: Ensure browser supports PWA
5. **Check installability criteria**:
   - Valid manifest with name, icons, start_url
   - Registered service worker
   - Served over HTTPS
   - Not already installed

### Offline Functionality Not Working

1. **Check service worker**: Verify it's active in DevTools
2. **Check cache**: Verify assets are cached in DevTools → Application → Cache Storage
3. **Test offline**: Enable offline mode in DevTools Network tab
4. **Check cache strategy**: Verify fetch event handler logic
5. **Check URLs**: Ensure URLs match exactly (case-sensitive)

## Best Practices

1. **Version Cache Names**: Increment cache version when updating assets
2. **Test Offline**: Always test offline functionality after changes
3. **Monitor Size**: Keep cached assets under 50MB total
4. **Update Regularly**: Keep service worker and manifest up to date
5. **Document Changes**: Note any customizations for future reference
6. **Test on Devices**: Test installation on real mobile devices
7. **Use Lighthouse**: Run regular audits to maintain PWA score
8. **Handle Errors**: Ensure graceful degradation when offline

## Browser Support

### Desktop
- ✅ Chrome 67+ (Windows, Mac, Linux, Chrome OS)
- ✅ Edge 79+ (Windows, Mac)
- ✅ Safari 15.4+ (Mac) - Limited support
- ⚠️ Firefox - Service workers supported, install UI varies

### Mobile
- ✅ Chrome 76+ (Android)
- ✅ Samsung Internet 11+ (Android)
- ✅ Safari 15.4+ (iOS) - Add to Home Screen
- ⚠️ Firefox Mobile - Limited install support

## Additional Resources

- [MDN PWA Guide](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps)
- [Google PWA Checklist](https://web.dev/pwa-checklist/)
- [Service Worker API](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API)
- [Web App Manifest](https://developer.mozilla.org/en-US/docs/Web/Manifest)
- [WhiteNoise Documentation](http://whitenoise.evans.io/)

## Support

For issues or questions about the PWA implementation:
1. Check browser console for errors
2. Review this documentation
3. Test with Chrome DevTools
4. Check WhiteNoise configuration in `settings.py`
5. Verify Django `collectstatic` was run successfully
