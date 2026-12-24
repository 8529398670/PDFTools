// Small pictures of PDF pages, for visual combine's tiles (js/arrange.js),
// drawn by PDF.js (static/vendor/pdfjs/) in this browser. It is fetched the
// first time a picture is wanted. A page is drawn when its tile comes into
// view, one at a time, and its canvas kept, so putting tiles in another order
// draws nothing again. Files are read a piece at a time, never whole.
const Thumbs = {
  BASE: "/vendor/pdfjs/",
  // The longest side drawn, in CSS pixels: a tile's height.
  SIDE: 128,
  library: null,
  // File -> { task , canvases: Map( page -> canvas ) }
  files: new Map(),
  queue: [],
  drawing: false,
  observer: null,

  load() {
    if ( !this.library ) {
      this.library = import( this.BASE + "pdf.min.mjs" ).then( ( pdfjs ) => {
        pdfjs.GlobalWorkerOptions.workerSrc = this.BASE + "pdf.worker.min.mjs";
        return pdfjs;
      } );
    }
    return this.library;
  },

  async open( file ) {
    const pdfjs = await this.load();
    const known = this.files.get( file );
    if ( !known ) return null;
    if ( !known.task ) {
      const range = new pdfjs.PDFDataRangeTransport( file.size , null );
      range.requestDataRange = async ( begin , end ) => {
        range.onDataRange( begin , new Uint8Array( await file.slice( begin , end ).arrayBuffer() ) );
      };
      known.task = pdfjs.getDocument( {
        range , disableAutoFetch: true , disableStream: true , verbosity: 0,
        cMapUrl: this.BASE + "cmaps/" , standardFontDataUrl: this.BASE + "standard_fonts/" , wasmUrl: this.BASE + "wasm/" , iccUrl: this.BASE + "iccs/",
      } );
    }
    return known.task.promise;
  },

  // Puts page (from 1) of file into sheet once sheet is in view. Until then,
  // and if it cannot be drawn, sheet keeps what it holds.
  show( sheet , file , page ) {
    if ( !this.files.has( file ) ) this.files.set( file , { task: null , canvases: new Map() } );
    const drawn = this.files.get( file ).canvases.get( page );
    if ( drawn ) {
      this.place( sheet , drawn );
      return;
    }
    if ( typeof IntersectionObserver === "undefined" ) return;
    if ( !this.observer ) {
      this.observer = new IntersectionObserver( ( entries ) => entries.forEach( ( entry ) => {
        if ( !entry.isIntersecting ) return;
        this.observer.unobserve( entry.target );
        this.queue.push( entry.target );
        this.work();
      } ) , { rootMargin: "300px" } );
    }
    sheet.thumb = { file , page };
    this.observer.observe( sheet );
  },

  place( sheet , canvas ) {
    sheet.replaceChildren( canvas );
    sheet.classList.add( "arrange-drawn" );
  },

  async work() {
    if ( this.drawing ) return;
    this.drawing = true;
    while ( this.queue.length ) {
      const sheet = this.queue.shift();
      // Tiles are made anew when the order changes: the new one asks again.
      if ( !sheet.isConnected ) continue;
      const { file , page } = sheet.thumb;
      try {
        const canvas = await this.draw( file , page );
        if ( !canvas ) continue;
        this.place( sheet , canvas );
      } catch ( error ) { /* the tile keeps the page's first words */ }
    }
    this.drawing = false;
  },

  async draw( file , number ) {
    const pdf = await this.open( file );
    if ( !pdf ) return null;
    const page = await pdf.getPage( number );
    const whole = page.getViewport( { scale: 1 } );
    const scale = this.SIDE * Math.min( 2 , window.devicePixelRatio || 1 ) / Math.max( whole.width , whole.height );
    const viewport = page.getViewport( { scale } );
    const canvas = document.createElement( "canvas" );
    canvas.width = Math.max( 1 , Math.round( viewport.width ) );
    canvas.height = Math.max( 1 , Math.round( viewport.height ) );
    canvas.setAttribute( "aria-hidden" , "true" );
    await page.render( { canvas , viewport } ).promise;
    page.cleanup();
    const known = this.files.get( file );
    if ( known ) known.canvases.set( number , canvas );
    return canvas;
  },

  // Lets go of every file but these.
  keep( files ) {
    for ( const [ file , known ] of this.files ) {
      if ( files.includes( file ) ) continue;
      this.files.delete( file );
      if ( known.task ) known.task.destroy().catch( () => {} );
    }
  },
};
