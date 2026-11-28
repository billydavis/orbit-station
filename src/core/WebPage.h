#pragma once

#include <Arduino.h>

// The board's web page (web/index.html), gzipped into flash by
// scripts/web_page.py on every build. Sent as is, with Content-Encoding: gzip.
extern const uint8_t WEB_PAGE_GZ[];
extern const size_t WEB_PAGE_GZ_LEN;

// A quoted ETag from the page's contents, so browsers can keep their copy
// until the page itself changes.
extern const char *const WEB_PAGE_ETAG;
