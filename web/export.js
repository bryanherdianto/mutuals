// Reads an Instagram data export (zip) and compares its lists.
// Nothing here uses the network: the file stays in the browser.

const FOLDER = "followers_and_following/";
const USERNAME = /^[a-z0-9._]+$/;

/** A problem with the file. The message is written for the person using the page. */
export class ExportError extends Error {}

/**
 * Read a zip that Instagram made. Every list holds lower-case usernames.
 * `account` and `date` come from the file name, so they are null if it was renamed.
 * `oldest` is the date of the earliest follow. A recent one can mean that the
 * export didn't cover "All time".
 */
export async function readExport(file) {
  const entries = await listEntries(file);
  const find = (name) => [...entries.keys()].filter((path) => path.endsWith(FOLDER + name));
  const read = async (path) => {
    try {
      return JSON.parse(await readEntry(file, entries.get(path)));
    } catch (error) {
      if (error instanceof ExportError) throw error;
      throw new ExportError(`${baseName(path)} is damaged. Download the export again.`);
    }
  };

  const [followingPath] = find("following.json");
  if (!followingPath) {
    throw new ExportError(
      find("following.html").length
        ? "This export is in HTML. Request it again and choose JSON as the format."
        : 'This zip has no follower lists. Request an export with "Followers and following" selected.',
    );
  }

  const followers = [];
  for (const path of followerPaths([...entries.keys()])) followers.push(...toFollows(await read(path), path));
  const following = toFollows(await read(followingPath), followingPath);
  if (following.length && !followers.length) {
    throw new ExportError("The follower list is empty, so everyone would look like they don't follow you back.");
  }

  const [pendingPath] = find("pending_follow_requests.json");
  const pending = pendingPath ? toEntries(await read(pendingPath)).map(toUsername).filter(Boolean) : [];

  const times = [...followers, ...following].map((follow) => follow.time).filter(Boolean);
  const [, account = null, date = null] = file.name?.match(/^instagram-(.+)-(\d{4}-\d{2}-\d{2})-/) ?? [];
  return {
    account,
    date,
    oldest: times.length ? new Date(times.reduce((a, b) => Math.min(a, b)) * 1000).toISOString().slice(0, 10) : null,
    followers: unique(followers.map((follow) => follow.username)),
    following: unique(following.map((follow) => follow.username)),
    pending: unique(pending),
  };
}

/** Who doesn't follow back, and who isn't followed back. `skipped` holds usernames to leave out. */
export function compare({ followers, following, pending }, skipped = []) {
  const followerSet = new Set(followers);
  const followingSet = new Set(following);
  const pendingSet = new Set(pending);
  const skippedSet = new Set(skipped);
  return {
    notFollowingBack: following.filter((name) => !followerSet.has(name) && !skippedSet.has(name)),
    // Someone with a pending request has been followed already, as far as the user can.
    notFollowed: followers.filter((name) => !followingSet.has(name) && !pendingSet.has(name) && !skippedSet.has(name)),
    mutual: following.filter((name) => followerSet.has(name)).length,
  };
}

/** Return followers_1.json, followers_2.json and so on, or throw if one is missing. */
function followerPaths(paths) {
  const byNumber = new Map();
  for (const path of paths) {
    const match = path.match(/followers_and_following\/followers_(\d+)\.json$/);
    if (match) byNumber.set(Number(match[1]), path);
  }
  const count = Math.max(1, ...byNumber.keys());
  return Array.from({ length: count }, (_, index) => {
    const path = byNumber.get(index + 1);
    if (!path) throw new ExportError(`followers_${index + 1}.json is missing. Download the export again.`);
    return path;
  });
}

/** Instagram stores a list bare or under a key, and a list of one as just that entry. */
function toEntries(data) {
  if (Array.isArray(data)) return data;
  if (!data || typeof data !== "object") return [];
  if (data.string_list_data || data.label_values) return [data];
  return Object.values(data).find(Array.isArray) ?? [];
}

function toFollows(data, path) {
  return toEntries(data).map((entry, index) => {
    const username = toUsername(entry);
    // Leaving someone out would make them look like they don't follow back.
    if (!username) throw new ExportError(`Entry ${index + 1} in ${baseName(path)} has no username this page can read.`);
    return { username, time: entry.string_list_data?.[0]?.timestamp };
  });
}

function toUsername(entry) {
  const link = entry?.string_list_data?.[0];
  const labels = entry?.label_values ?? [];
  const candidates = [
    link?.value, // Followers.
    entry?.title, // Following.
    link?.href?.split("?")[0].replace(/\/$/, "").split("/").pop(),
    // Follow requests. The username comes last, which still works if the labels are translated.
    (labels.find(({ label }) => label === "Username") ?? labels.at(-1))?.value,
  ];
  return candidates.map((name) => String(name ?? "").toLowerCase()).find((name) => USERNAME.test(name));
}

const unique = (names) => [...new Set(names)];
const baseName = (path) => path.split("/").pop();

// --- Zip files ---------------------------------------------------------------
// Only slices are read, so a full export with photos doesn't have to fit in memory.

const readBytes = async (file, start, end) => new DataView(await file.slice(start, end).arrayBuffer());

/** Return a map from path to where that file is in the zip. */
async function listEntries(file) {
  const END_SIZE = 22;
  const tail = await readBytes(file, Math.max(0, file.size - END_SIZE - 0xffff), file.size);
  let end = tail.byteLength - END_SIZE;
  while (end >= 0 && tail.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new ExportError("This isn't a complete zip file. Use the zip that Instagram gave you.");

  const count = tail.getUint16(end + 10, true);
  const size = tail.getUint32(end + 12, true);
  const start = tail.getUint32(end + 16, true);
  if (count === 0xffff || size === 0xffffffff || start === 0xffffffff) {
    throw new ExportError('This export is too big to read. Request one with only "Followers and following".');
  }

  const directory = await readBytes(file, start, start + size);
  const entries = new Map();
  try {
    for (let index = 0, at = 0; index < count; index++) {
      if (directory.getUint32(at, true) !== 0x02014b50) throw new RangeError("Not a directory entry");
      const nameSize = directory.getUint16(at + 28, true);
      const name = new TextDecoder().decode(new Uint8Array(directory.buffer, at + 46, nameSize));
      entries.set(name, {
        method: directory.getUint16(at + 10, true),
        size: directory.getUint32(at + 20, true),
        start: directory.getUint32(at + 42, true),
      });
      at += 46 + nameSize + directory.getUint16(at + 30, true) + directory.getUint16(at + 32, true);
    }
  } catch (error) {
    if (error instanceof RangeError) throw new ExportError("This zip is damaged. Download the export again.");
    throw error;
  }
  return entries;
}

async function readEntry(file, { method, size, start }) {
  const header = await readBytes(file, start, start + 30);
  const dataStart = start + 30 + header.getUint16(26, true) + header.getUint16(28, true);
  const data = file.slice(dataStart, dataStart + size);
  if (method === 0) return data.text();
  if (method !== 8) throw new ExportError("This zip is packed in a way this page can't read.");
  return new Response(data.stream().pipeThrough(new DecompressionStream("deflate-raw"))).text();
}
