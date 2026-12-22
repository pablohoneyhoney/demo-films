# Posting the films

Uploading and editing a post are visible to others: ask before each, and keep the post's status as it is (a draft stays a draft).

## WordPress.com

These steps use the WordPress.com MCP server's tools, for an agent that has that server connected; the names below are the ones it gives. Without it, the WordPress REST API does the same work: upload each file to the site's `media` endpoint, then update the post's content.

1. **Size.** Find the site's upload limit first; many sites stop near 20 MB. Film with `--max-mb` a little under it, rather than re-encoding by hand.
2. **Upload.** `wpcom-media-upload` gives one upload grant per file. Send each file to its grant's URL with `curl` from a short script that reads the grants from a temporary file. Then call `wpcom-media-create` with the grant's `upload_ref`, the file's `sha256` and the post's id. Delete the file of grants when done, and never print a grant's token into the conversation or a log.
3. **Place.** Use the post-sections tools (`wpcom-post-sections-list`, then `-replace` or `-insert`). Each call needs the post's latest `modified` and `content_hash`, which every call returns. A video block that fills the column's width, playing on its own, looping and muted:

   ```
   <!-- wp:video {"autoplay":true,"id":<media id>,"loop":true,"muted":true,"playsInline":true,"align":"full"} -->
   <figure class="wp-block-video alignfull"><video autoplay controls loop muted playsinline src="<file URL>"></video></figure>
   <!-- /wp:video -->
   ```

   Browsers only let a video start by itself when it is muted. On sites with VideoPress, the editor turns these blocks into VideoPress embeds when the post is next opened. An embed's address then carries the same choices as parameters: `autoPlay=true&loop=true&muted=true&playsinline=true`. Keep them when editing such a block.
4. **Read it back.** Fetch the post after the edits and check that every block is the one meant, in its place, with its settings.

**A stale editor overwrites.** If the post is open in someone's editor, their next save puts back the content they loaded, undoing edits made through the tools. Before editing, ask whether the post is open. After editing, tell the user to reload the editor without saving.

## Elsewhere

Anything that takes an MP4 takes these as they are: H.264, 1080p, 60 fps, no sound, `faststart` for playing while it loads. For a GIF, ask first: GIFs of a screen are large and banded, and most places that take a GIF take a muted looping MP4 too.
