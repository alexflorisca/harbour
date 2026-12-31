from app import article

PAGE = """<html><head><title>How to descale a kettle</title></head><body>
<header class="site-header"><a href="/">Logo</a><nav><a href="/a">Home</a> <a href="/b">About</a></nav></header>
<div class="wrap" style="display:flex">
<main style="width:700px;font-family:Georgia;position:absolute;z-index:9"><article class="post">
<h1 style="font-size:40px;color:#c00">How to descale a kettle</h1>
<p class="byline">By Sam, 3 May</p>
<figure><img src="/img/kettle.jpg" width="600"><figcaption>A kettle, descaled</figcaption></figure>
<img src="/pixel.gif" width="1" height="1">
<p>Fill the kettle halfway with equal parts white vinegar and water, then bring it to the boil and leave it.</p>
<p onclick="steal()">Leave it for an hour, empty it and rinse it twice with fresh water before using it again,
to lose the taste. <a href="javascript:steal()">bad</a> <a href="/more">more</a></p>
<p style="display:none">Hidden promotional text that should never be clipped into anybody's notes at all.</p>
<p>Citric acid works too and doesn't smell, which some people prefer when they have to do it every month.</p>
<div class="share-bar"><a href="x">Twitter</a><a href="y">Facebook</a></div>
</article>
<div class="related"><h3>Related</h3><ul><li><a href="/1">Descale a coffee machine quickly and cheaply</a></li></ul></div>
</main>
<aside class="sidebar"><p>Subscribe to our newsletter for more tips on all sorts of things around the house.</p></aside>
</div><footer>Copyright 2026 Example Ltd. All rights reserved and so on and so forth.</footer>
<script>alert(1)</script><iframe src="https://evil.example"></iframe></body></html>"""


def test_the_article_keeps_its_layout_without_the_page_around_it():
    out = article.find_article(PAGE, "https://example.com/kettle")
    assert out.startswith('<div data-clip="article">')
    for kept in ("white vinegar", "Citric acid", "By Sam", "A kettle, descaled", 'src="https://example.com/img/kettle.jpg"',
                 "font-size: 40px", "color: #c00", "font-family: Georgia", 'href="https://example.com/more"'):
        assert kept in out, kept
    for gone in ("Logo", "Home", "Twitter", "Related", "coffee machine", "newsletter", "Copyright", "Hidden promotional",
                 "<script", "alert(", "<iframe", "onclick", "javascript:", "class=", "position", "z-index", "pixel.gif"):
        assert gone not in out, gone
    # A fixed width becomes a largest width, so the page still fits a phone.
    assert "max-width: 700px" in out and "width:700px" not in out


def test_no_article_on_a_page_of_links():
    page = "<html><body><ul>" + "".join(f'<li><a href="/{i}">Link {i}</a></li>' for i in range(30)) + "</ul></body></html>"
    assert article.find_article(page, "https://example.com/") is None


def test_unsafe_css_is_dropped():
    page = ("<html><body><div style=\"background:url(javascript:x);color:red;behavior:url(x.htc);width:expression(1);"
            "-webkit-transform:rotate(1deg);margin:-40px;padding:0px\">" + "<p>Some running text in the article. " * 20
            + "</p></div></body></html>")
    out = article.find_article(page, "https://example.com/")
    assert "color: red" in out
    for bad in ("url(", "javascript", "behavior", "expression", "transform", "-40px", "padding"):
        assert bad not in out


EVERNOTE = (
    '<div style="font-family: Arial; color: rgb(0,0,0)"><div style="margin: 0px; padding: 0px;">'
    '<div style="float:left; width:200px"><a href="http://x.example/a">Home</a> <a href="http://x.example/b">Shop</a> '
    '<a href="http://x.example/c">Blog</a> <a href="http://x.example/d">Contact</a></div>'
    '<div style="float:left; width:506px; font-size: 15px">'
    '<h1 style="font-size: 30px">Six lessons</h1><img src="/api/files/abc/content" alt="cover">'
    + "".join(f'<p style="margin: 0 0 1em">Lesson {i}: a paragraph of the article with enough words to count as running text, '
              "and then some more words.</p>" for i in range(6))
    + '</div><div style="clear:both">Share: <a href="http://t.example">Twitter</a></div></div></div>'
    '<p><a href="http://x.example/post">http://x.example/post</a></p>'
)


def test_an_evernote_clip_is_laid_out_like_a_clip():
    assert article.evernote_clip_url(EVERNOTE) == "http://x.example/post"
    out = article.reformat_evernote_clip(EVERNOTE)
    assert out.startswith('<p><a href="http://x.example/post">')
    assert out.count("http://x.example/post") == 2  # the link at the top, nowhere else
    assert 'src="/api/files/abc/content"' in out and "Lesson 5" in out and "font-size: 30px" in out
    for gone in ("Shop", "Contact", "Twitter"):
        assert gone not in out


def test_a_note_someone_wrote_is_not_a_clip():
    note = '<div>My thoughts on the article</div><p><a href="http://x.example/post">http://x.example/post</a></p>'
    assert article.evernote_clip_url(note) is None
    assert article.reformat_evernote_clip(note) is None


def test_imported_clips_are_laid_out_once_and_can_be_restored(tmp_path, monkeypatch):
    import os

    from app.config import get_settings

    monkeypatch.setitem(os.environ, "HARBOUR_DATA_DIR", str(tmp_path))
    for k, v in dict(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_SEMANTIC="off").items():
        monkeypatch.setitem(os.environ, k, v)
    get_settings.cache_clear()
    from app import items
    from app.jobs import refresh
    from app.db import connect, init_db, transaction

    init_db()
    with transaction() as c:
        clip = items.create_item(c, kind="note", title="Six lessons", body_html=EVERNOTE, source="evernote", source_ref="a")
        own = items.create_item(c, kind="note", title="Mine", source="evernote", source_ref="b",
                                body_html='<div style="x">' * 6 + "My own words" + "</div>" * 6)
    refresh.evernote_clips_refresh(None, {})
    refresh.evernote_clips_refresh(None, {})  # once only
    with connect() as c:
        body = c.execute("SELECT body_html, body_text FROM items WHERE id = ?", (clip,)).fetchone()
        mine = c.execute("SELECT body_html FROM items WHERE id = ?", (own,)).fetchone()["body_html"]
    assert 'data-clip="article"' in body["body_html"] and "Shop" not in body["body_html"]
    assert "Lesson 3" in body["body_text"]
    assert "data-clip" not in mine
    [rev] = items.list_revisions(clip)
    assert items.get_revision(clip, rev["id"])["body_html"] == EVERNOTE
    get_settings.cache_clear()


def test_a_clips_pictures_are_kept_with_the_note(tmp_path, monkeypatch):
    import os

    from app.config import get_settings

    monkeypatch.setitem(os.environ, "HARBOUR_DATA_DIR", str(tmp_path))
    for k, v in dict(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_SEMANTIC="off").items():
        monkeypatch.setitem(os.environ, k, v)
    get_settings.cache_clear()
    from app import clipper, items
    from app.db import connect, init_db, transaction

    init_db()
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    monkeypatch.setattr(clipper, "fetch", lambda url: (url, png, "image/png") if "ok" in url else (_ for _ in ()).throw(
        clipper.ClipError("gone")))
    body = ('<p>x</p><div data-clip="article"><img src="https://a.example/ok.png"><img src="https://a.example/gone.png">'
            '</div><img src="https://a.example/ok.png">')
    with transaction() as c:
        item_id = items.create_item(c, kind="note", title="t", body_html=body, source="web", source_ref="u")
    assert clipper.keep_pictures(item_id) == 1
    with connect() as c:
        html = c.execute("SELECT body_html FROM items WHERE id = ?", (item_id,)).fetchone()["body_html"]
    assert html.count("/api/files/") == 1 and "gone.png" in html
    # Pictures outside the clip are the note's own business.
    assert html.endswith('<img src="https://a.example/ok.png"/>')
    get_settings.cache_clear()


def test_share_counts_ads_and_comments_are_taken_out():
    para = "<p>A paragraph of the article itself, long enough to be running text with a full stop. And more.</p>"
    page = ("<html><body><div>" + '<img src="https://a.example/nav.gif" usemap="#m">' + "<h1>Title</h1>" + para * 6
            + "<div>This page has been shared 2073 times. View these Tweets.</div><div>1.6k 51 2,925</div>"
            + '<a href="https://www.amazon.co.uk/dp/1?tag=x-21"><img src="https://a.example/book.jpg"></a>'
            + "<h3>Also on Jamie Oliver</h3><div><p>Great recipe!!! I made it twice and loved it.</p></div>"
            + "</div></body></html>")
    out = article.find_article(page, "https://a.example/post")
    assert "A paragraph of the article" in out
    for gone in ("shared 2073", "1.6k", "book.jpg", "Also on", "Great recipe", "nav.gif"):
        assert gone not in out, gone


def test_a_grid_that_held_a_sidebar_becomes_a_plain_block():
    para = "<p>A paragraph of the article itself, long enough to be running text with a full stop. And more.</p>"
    page = ('<html><body><div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr))">'
            '<header><h1>Kettle</h1></header><div>' + para * 8 + '</div><section class="sidebar"><p>x</p></section>'
            '<div><div>Like 151</div><div>1.6k</div><span>SHARE THIS ARTICLE:</span></div></div></body></html>')
    out = article.find_article(page, "https://a.example/post")
    assert "grid" not in out and "Kettle" in out
    for gone in ("151", "1.6k", "SHARE"):
        assert gone not in out
    cards = "".join(f"<div><img src='/c{i}.jpg'><p>Card {i} with words</p></div>" for i in range(4))
    page = f'<html><body><h1>Gallery</h1>{para * 4}<div style="display:grid;grid-template-columns:1fr 1fr">{cards}</div></body></html>'
    assert "auto-fit" in article.find_article(page, "https://a.example/g")


def test_short_bits_of_the_articles_own_text_stay():
    para = "<p>A paragraph of the article itself, long enough to be running text with a full stop. And more.</p>"
    page = ("<html><body><article><h1>Pancakes</h1><div>11.25.13</div>" + para * 4
            + '<ul><li><span>2 </span><a href="/egg"><span>large eggs</span></a></li><li><span>300ml</span> milk</li></ul>'
            + '<p>Follow along on <a href="https://facebook.com/x">Facebook</a>, <a href="https://pinterest.com/x">Pinterest</a>'
            + ' and Instagram for more recipes like this one every week.</p>'
            + "<pre><code>page.getByPlaceholder(<span>'Search...'</span>)</code></pre>"
            + '<ol><li><cite>A book</cite>. ISBN <a href="/isbn">978-0-684-80001-1</a>. pp. <span>68</span>–69.</li></ol>'
            + '<figure><a href="/wiki/File:Kettle"><img src="https://u.example/192px-Electric_kettle_-_%D0%AD%D0%BB.JPG"></a>'
            + "<figcaption>An electric kettle</figcaption></figure><p>@sam said hello to everyone here today, and then left.</p>"
            + "</article></body></html>")
    out = article.find_article(page, "https://a.example/p")
    for kept in ("2 ", "300ml", "Facebook", "Pinterest", "'Search...'", "978-0-684-80001-1", "68", "11.25.13",
                 "192px-Electric_kettle", "@sam"):
        assert kept in out, kept


def test_share_notices_and_edit_links_go_wherever_they_are():
    para = "<p>A paragraph of the article itself, long enough to be running text with a full stop. And more.</p>"
    page = ("<html><body><article><h2>History<span>[<a href='/e'>edit</a>]</span></h2>" + para * 5
            + "<ol><li><p>This page has been shared 2073 times. View these Tweets.</p></li></ol>"
            + "<ul><li><span>55,333</span></li><li><span>433</span></li><li>151 likes</li></ul><p>_______</p>"
            + '<dl style="display:grid"><dt>Author</dt><dd>Guido</dd><dt>Status</dt><dd>Active</dd></dl>'
            + "</article></body></html>")
    out = article.find_article(page, "https://a.example/p")
    assert "History" in out and "Guido" in out and "max-content" in out
    for gone in ("edit", "2073", "55,333", "151 likes", "____"):
        assert gone not in out, gone
