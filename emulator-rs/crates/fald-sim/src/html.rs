//! A self-contained offline HTML viewer: frames as base64 PNG data URIs, a slider, play/pause and a metrics line.
//! No external URLs, no network.

/// Standard base64 with padding.
#[must_use]
pub fn base64(data: &[u8]) -> String {
    const A: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(data.len().div_ceil(3) * 4);
    for c in data.chunks(3) {
        let b = [c.first().copied().unwrap_or(0), c.get(1).copied().unwrap_or(0), c.get(2).copied().unwrap_or(0)];
        let n = (u32::from(b[0]) << 16) | (u32::from(b[1]) << 8) | u32::from(b[2]);
        let ch = |shift: u32| char::from(A.get(((n >> shift) & 63) as usize).copied().unwrap_or(b'='));
        out.push(ch(18));
        out.push(ch(12));
        out.push(if c.len() > 1 { ch(6) } else { '=' });
        out.push(if c.len() > 2 { ch(0) } else { '=' });
    }
    out
}

/// One frame of the viewer: the two PNG views and a caption.
pub struct Slide {
    /// PNG of the main view.
    pub main: Vec<u8>,
    /// PNG of the shadow view.
    pub shadow: Vec<u8>,
    /// Caption (plain text).
    pub caption: String,
}

fn js_string(s: &str) -> String {
    let body: String = s
        .chars()
        .map(|c| match c {
            '"' => "\\\"".to_string(),
            '\\' => "\\\\".to_string(),
            '<' => "\\u003c".to_string(),
            c if c.is_control() => " ".to_string(),
            c => c.to_string(),
        })
        .collect();
    format!("\"{body}\"")
}

const PAGE: &str = r#"<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>@TITLE@</title>
<style>
body{background:#111;color:#ddd;font:14px monospace;margin:1em}
img{image-rendering:pixelated;width:48%;min-width:320px;border:1px solid #333;background:#000}
#cap{margin:.5em 0;white-space:pre}
input[type=range]{width:60%}
</style></head><body>
<h3>@TITLE@</h3>
<div><img id="a" alt="luminance, white = 1200 cd/m2"><img id="b" alt="shadows, white = 2 cd/m2"></div>
<div>left: white = 1200 cd/m2 &nbsp; right: white = 2 cd/m2 (shows halos)</div>
<div id="cap"></div>
<button id="play">play</button> <input id="s" type="range" min="0" max="@LAST@" value="0">
<script>
const main=[@MAIN@];const shadow=[@SHADOW@];const caps=[@CAPS@];
const a=document.getElementById("a"),b=document.getElementById("b"),s=document.getElementById("s"),cap=document.getElementById("cap");
let timer=null;
function show(i){a.src="data:image/png;base64,"+main[i];b.src="data:image/png;base64,"+shadow[i];cap.textContent=caps[i];s.value=i;}
s.oninput=()=>show(+s.value);
document.getElementById("play").onclick=function(){
 if(timer){clearInterval(timer);timer=null;this.textContent="play";return;}
 this.textContent="pause";
 timer=setInterval(()=>show((+s.value+1)%main.length),@MS@);};
show(0);
</script></body></html>
"#;

/// The viewer page; `ms` is the time per frame while playing.
#[must_use]
pub fn page(title: &str, slides: &[Slide], ms: u32) -> String {
    let list = |f: &dyn Fn(&Slide) -> String| slides.iter().map(f).collect::<Vec<_>>().join(",");
    let safe: String = title.chars().filter(|c| c.is_ascii_alphanumeric() || " _-:.".contains(*c)).collect();
    PAGE.replace("@TITLE@", &safe)
        .replace("@LAST@", &slides.len().saturating_sub(1).to_string())
        .replace("@MAIN@", &list(&|s| format!("\"{}\"", base64(&s.main))))
        .replace("@SHADOW@", &list(&|s| format!("\"{}\"", base64(&s.shadow))))
        .replace("@CAPS@", &list(&|s| js_string(&s.caption)))
        .replace("@MS@", &ms.to_string())
}
