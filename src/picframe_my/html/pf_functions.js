
async function getData() {
    const response = await fetch("/?all");
    return response.json();
}


function createSpans() {
    let span_div_html = "";
    let section;
    let group;
    /* ids is defined in index.html. section, group and hint are optional */
    Object.entries(ids).forEach(([element_id, element]) => {
        if (element.section !== section || element.group !== group) {
            if (group !== undefined) {
                span_div_html += "</div>";
            }
            if (element.section !== section) {
                section = element.section;
                span_div_html += `<h2>${section}</h2>`;
            }
            group = element.group;
            if (group !== undefined) {
                span_div_html += `<div class="pf_row"><span class="pf_label">${group}</span>`;
            }
        }
        let description = element_id.replace("_", " ");
        if (element.desc !== undefined) {
            description = element.desc;
        }
        if (element.type === "bool" || element.type === "action") {
            span_div_html += `<span class="pf_span off" id=${element_id} onclick="toggle('${element_id}')">${description}</span>`
        } else {
            let width = element.width === undefined ? TYPES[element.type][0] : element.width;
            let hint = element.hint === undefined ? "" : ` <small>${element.hint}</small>`;
            span_div_html += `<span class="pf_span">${description} <input id="${element_id}" aria-label="${element_id}" style="width: ${width}ch;">${hint}</span>`;
        }
    });
    if (group !== undefined) {
        span_div_html += "</div>";
    }
    span_div = document.getElementById("spans");
    span_div.innerHTML = span_div_html;

    // make enter press upload button
    span_div.addEventListener("keyup", event => {
        if (event.keyCode === 13) { // enter key
            event.preventDefault();
            uploadValues();
        }
    });
}


function isNumeric(num) {
    return (typeof(num) === 'number' || typeof(num) === "string" && num.trim() !== '') && !isNaN(num);
}


function formatValue(element, value) {
    if (isNumeric(value)) {
        value = parseFloat(value);
        if (element.type === "number") { // integer or float
            if (Math.floor(value) !== value) { //float
                value = value.toFixed(2);
            }
        } else if (element.type === "date") {
            let date = new Date(value * 1000); // js uses ms
            value = `${date.getFullYear()}/${date.getMonth() + 1}/${date.getDate()}`;
        }
    } else if (element.type === "bool") {
        value = (value == true || value === "true" || value === "True" || value === "ON");
    }
    return value;
}


/* show which text fields are on, and whether all are off. Elements have "text" of field name, or "" for all off */
function updateText(show_text) {
    if (show_text === undefined) {
        return;
    }
    const fields = show_text.split(" ").filter(field => field !== "");
    Object.entries(ids).forEach(([element_id, element]) => {
        if (element.text !== undefined) {
            element.val = (element.text === "" ? fields.length === 0 : fields.includes(element.text));
            document.getElementById(element_id).className = (element.val ? "pf_span on" : "pf_span off");
        }
    });
}


function showFolder(folder) {
    let docElement = document.getElementById("current_folder");
    if (docElement !== null && folder !== undefined) {
        docElement.textContent = folder;
    }
}


/* show the values now in use. Input boxes that have been edited, but not uploaded, are left alone */
function refreshData() {
    return getData().then(ret_val => {
        Object.entries(ret_val).forEach(([key, val]) => {
            if (!(key in ids)) {
                return;
            }
            let element = ids[key];
            let docElement = document.getElementById(key);
            element.val = formatValue(element, val);
            if (element.type === "bool") {
                docElement.className = (element.val ? "pf_span on" : "pf_span off");
            } else {
                let edited = element.shown !== undefined && docElement.value !== element.shown;
                element.shown = String(element.val);
                if (!edited) {
                    docElement.value = element.shown;
                }
            }
        });
        updateText(ret_val.show_text);
        showFolder(ret_val.current_folder);
        current_folder = ret_val.current_folder;
    });
}


let current_folder;
let poll_count = 0;

/* refresh when the folder being shown changes and every 20s in case of changes made elsewhere. Getting
 all the values can be slow for the server so it isn't done each time */
async function repeatRefresh() {
    try {
        if (!document.hidden) {
            poll_count += 1;
            const response = await fetch("/?current_folder");
            const folder = (await response.json()).current_folder;
            if (folder !== current_folder || poll_count >= 10) {
                poll_count = 0;
                await refreshData();
            }
        }
    } catch (e) {
        console.log("refresh failed:" + e); // picframe might be restarting
    }
    setTimeout(repeatRefresh, 2000);
}


function uploadValues() {
    let uploads = [];
    Object.entries(ids).forEach(([element_id, element]) => { //ids declared previous to this script in each page
        if (element.fn === "setter" && element.type !== "bool") { // done by toggle function.
            let docElement = document.getElementById(element_id);
            if (docElement.value != element.val) {
                console.log("updating:" + element_id + "->" + docElement.value + ":was:" + element.val + ":");
                element.val = docElement.value;
                element.shown = docElement.value;
                uploads.push(fetch(`/?${element_id}=${encodeURIComponent(docElement.value)}`));
            }
        }
    });
    if (uploads.length > 0) {
        Promise.all(uploads).then(refreshData);
    }
}


function toggle(id) {
    let element = ids[id];
    if (element.type === "bool") { //toggle val and class
        element.val = !(element.val);
    }
    let cmd = `/?${id}=${element.val}`
    if (element.fn !== "setter") { // i.e. use fn
        cmd = `/?${element.fn}`;
        cmd = cmd.replace('$val', element.val);
    }
    let docElement = document.getElementById(id);
    let css = (element.val ? "pf_span on" : "pf_span off"); // return to this
    docElement.className = "pf_span flash";
    console.log(cmd);
    fetch(cmd).then(() => {
        afterFlash(docElement, css);
        refreshData(); // others might have changed too
    });
}


function afterFlash(element, css) {
    element.className = css; //TODO slight time delay?
}


// the super slimmed down python server doesn't load style sheets from file so this is
// done using javascript!
function setStyle() {
    var x = document.createElement("STYLE");
    var t = document.createTextNode("body {\
        background-color: black;\
        color:rgb(94, 89, 79);\
        font-family: 'Lucida Sans', 'Lucida Sans Regular', 'Lucida Grande', 'Lucida Sans Unicode', Geneva, Verdana, sans-serif;\
    }\
    button {\
        margin: 5px;\
        padding: 10px;\
        border: none;\
        border-radius: 8px;\
        font-weight: bold;\
    }\
    .off {\
        background-color: maroon;\
        color:powderblue;\
    }\
    .on {\
        background-color: olivedrab;\
        color:rebeccapurple;\
    }\
    .flash {\
        background-color: orange;\
        color:powderblue;\
    }\
    h2 {\
        border-bottom: 1px solid;\
    }\
    .pf_label {\
        display: inline-block;\
        width: 10em;\
    }\
    .pf_span {\
        margin: 2px;\
        padding: 4px;\
        border-style: solid;\
        display: inline-block;\
    }");
    x.appendChild(t);
    document.head.appendChild(x);
}
