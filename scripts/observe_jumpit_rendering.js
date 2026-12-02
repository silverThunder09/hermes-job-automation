// Evaluate this expression once on an already-open public desktop detail page.
// No navigation, clicks, mutation, network or storage; consume the result in memory.
(() => {
    const mains = document.querySelectorAll('main');
    if (mains.length !== 1 || document.readyState !== 'complete' ||
        !/^https:\/\/jumpit\.saramin\.co\.kr\/position\/[0-9]{1,40}$/.test(location.href) ||
        document.querySelector('link[rel="canonical"]')?.href !== location.href) {
        throw new Error('Not a loaded canonical Jumpit detail.');
    }
    const main = mains[0];
    const nodes = [main, ...main.querySelectorAll('*')];
    if (nodes.length > 4096) throw new Error('Unsupported detail size.');
    const hidden = [], actions = [];
    for (const [index, node] of nodes.entries()) {
        const rect = node.getBoundingClientRect();
        if (!node.childElementCount && node.textContent.trim() && rect.width === 0 && rect.height === 0) {
            const tooltip = node.matches('li > .ai_tooltip > div > em') && node.parentElement.parentElement;
            if (getComputedStyle(tooltip || node).display === 'none') {
                hidden.push(index);
            }
        }
        if (node.matches('aside[aria-label="포지션정보 우측 메뉴"] button') &&
            ['지원하기', '지원 마감'].includes(node.innerText.trim()) && rect.width > 0 && rect.height > 0 &&
            node.checkVisibility({opacityProperty: true, visibilityProperty: true}) &&
            (node.innerText.trim() === '지원 마감' || (!node.matches(':disabled,[aria-disabled="true"]') &&
                getComputedStyle(node).pointerEvents !== 'none'))) actions.push(index);
    }
    return {format: 'public-posting-capture-v2', source: 'jumpit_public_browser', url: location.href,
        observed_at: new Date().toISOString(), parts: [{html: main.outerHTML, text: main.innerText}],
        rendering: {hidden_leaves: hidden, visible_action: actions.length === 1 ? actions[0] : null}};
})()
