import assert from "node:assert/strict";
import { test } from "node:test";
import { deflateRawSync } from "node:zlib";

import { ExportError, compare, readExport } from "../web/export.js";

const NAME = "instagram-some.user-2026-12-30-AbCd1234.zip";
const FOLDER = "connections/followers_and_following/";

const follower = (name, timestamp = 1700000000) => ({
  title: "",
  media_list_data: [],
  string_list_data: [{ href: `https://www.instagram.com/${name}`, value: name, timestamp }],
});
const followed = (name, timestamp = 1700000000) => ({
  title: name,
  string_list_data: [{ href: `https://www.instagram.com/_u/${name}`, timestamp }],
});
const request = (name, label = "Username") => ({
  timestamp: 1700000000,
  media: [],
  label_values: [{ label: "URL", value: "" }, { label: "Name", value: "someone" }, { label, value: name }],
});

/** Build a zip from {path: data}. Text is kept as it is and anything else becomes JSON. */
function zip(files, { name = NAME, compress = false } = {}) {
  const parts = [];
  const directory = [];
  let offset = 0;
  for (const [path, data] of Object.entries(files)) {
    const raw = Buffer.from(typeof data === "string" ? data : JSON.stringify(data));
    const body = compress ? deflateRawSync(raw) : raw;
    const pathBytes = Buffer.from(path);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(pathBytes.length, 26);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(compress ? 8 : 0, 10);
    central.writeUInt32LE(body.length, 20);
    central.writeUInt32LE(raw.length, 24);
    central.writeUInt16LE(pathBytes.length, 28);
    central.writeUInt32LE(offset, 42);
    parts.push(local, pathBytes, body);
    directory.push(central, pathBytes);
    offset += 30 + pathBytes.length + body.length;
  }
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(Buffer.concat(directory).length, 12);
  end.writeUInt32LE(offset, 16);
  return new File([...parts, ...directory, end], name);
}

const lists = (followers, following, more = {}) => ({
  [`${FOLDER}followers_1.json`]: followers,
  [`${FOLDER}following.json`]: { relationships_following: following },
  ...more,
});

const rejects = (file, message) =>
  assert.rejects(readExport(file), (error) => {
    assert.ok(error instanceof ExportError, String(error));
    assert.match(error.message, message);
    return true;
  });

for (const compress of [false, true]) {
  test(`reads every list from a ${compress ? "compressed" : "stored"} zip`, async () => {
    const files = lists([follower("fan"), follower("Mutual", 1500000000)], [followed("mutual"), followed("star")], {
      [`${FOLDER}followers_2.json`]: [follower("second")],
      [`${FOLDER}pending_follow_requests.json`]: [request("asked")],
    });
    assert.deepEqual(await readExport(zip(files, { compress })), {
      account: "some.user",
      date: "2026-12-30",
      oldest: "2017-07-14",
      followers: ["fan", "mutual", "second"],
      following: ["mutual", "star"],
      pending: ["asked"],
    });
  });
}

test("reads a list of one, which isn't wrapped in a list", async () => {
  const more = { [`${FOLDER}pending_follow_requests.json`]: request("asked") };
  const result = await readExport(zip(lists(follower("only"), [followed("only")], more)));
  assert.deepEqual([result.followers, result.pending], [["only"], ["asked"]]);
});

test("reads follow requests with translated labels", async () => {
  const more = { [`${FOLDER}pending_follow_requests.json`]: [request("asked", "Nama pengguna")] };
  assert.deepEqual((await readExport(zip(lists([follower("a")], [], more)))).pending, ["asked"]);
});

test("a renamed file has no account or date", async () => {
  const result = await readExport(zip(lists([follower("a")], []), { name: "export.zip" }));
  assert.deepEqual([result.account, result.date], [null, null]);
});

test("explains files it can't use", async () => {
  await rejects(new File(["not a zip"], NAME), /complete zip/);
  await rejects(new File([], NAME), /complete zip/);
  await rejects(zip({ "media/photo.jpg": "x" }), /no follower lists/);
  await rejects(zip({ [`${FOLDER}following.html`]: "<html>" }), /choose JSON/);
  await rejects(zip(lists("[{", [followed("a")])), /followers_1\.json is damaged/);
  await rejects(zip(lists([], [followed("a")])), /follower list is empty/);
});

test("stops when a follower would be left out", async () => {
  await rejects(zip(lists([follower("a"), { title: "" }], [followed("a")])), /Entry 2 in followers_1\.json/);
  await rejects(zip({ [`${FOLDER}following.json`]: [followed("a")] }), /followers_1\.json is missing/);
  const gap = { [`${FOLDER}followers_3.json`]: [follower("c")] };
  await rejects(zip(lists([follower("a")], [], gap)), /followers_2\.json is missing/);
});

test("compares the lists", () => {
  const data = { followers: ["fan", "mutual", "asked", "ex"], following: ["mutual", "star", "brand"], pending: ["asked"] };
  assert.deepEqual(compare(data, ["brand", "ex"]), { notFollowingBack: ["star"], notFollowed: ["fan"], mutual: 1 });
});
