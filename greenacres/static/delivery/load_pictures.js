// Draws the saved plan for the Loading Guide PDF and the load email, with the Designer's sheds.
// The 3D code loads only when a picture is needed.

/** { key, pictures: { [name]: JPEG data URL } } for the names LoadScene.picture knows. `key` tells the server which plan was drawn. */
export async function drawLoad(url, names) {
  const [{ LoadScene }, response] = await Promise.all([
    import('./load_scene.js'),
    fetch(url, { cache: 'no-store', headers: { Accept: 'application/json' } }),
  ]);
  if (!response.ok || response.redirected) throw new Error('The load could not be read');
  const drawing = await response.json();
  const scene = new LoadScene();
  try {
    scene.setModels(drawing);
    return { key: drawing.key, pictures: Object.fromEntries(names.map((name) => [name, scene.picture(name, drawing)])) };
  } finally {
    scene.dispose();
  }
}

/** Resolves or rejects with `work`, but never waits longer than `ms`. */
export const within = (ms, work) => Promise.race([work,
  new Promise((_, reject) => { setTimeout(() => reject(new Error('Drawing took too long')), ms); })]);
