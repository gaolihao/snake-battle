// Which game this is. The server's own page always plays there. The public page, which
// `scripts/build_page.py` makes, can also play alone, with the arena inside this browser.

const { server } = document.documentElement.dataset;
const alone = new URLSearchParams(location.search).get('alone');

export const solo = server === '' || (server !== undefined && alone !== null);
export const choice = Boolean(server); // can this visitor choose between the two?
export const off = solo && alone === 'off'; // playing alone only because the server didn't answer
export const home = server || location.origin; // where the server is

/** The server can't be reached, so play alone instead. */
export const playAlone = () => location.replace('?alone=off');
