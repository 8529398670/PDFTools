// Pages as pictures, in the browser: app/actions/pdf_to_images.py, drawn by
// PDF.js (static/vendor/pdfjs/) on a canvas of the worker's own. The PDF is
// read a piece at a time, and one page is in memory at once.
const LocalPageImages = {
  DEFAULTS: { format: "jpg" , dpi: 150 , pages: "all" },
  BASE: "/vendor/pdfjs/",
  JPEG_QUALITY: 0.9,
  MAX_PIXELS: 100000000,
  library: null,

  load() {
    if ( !this.library ) {
      // PDF.js asks window where it was loaded from; a worker has only self.
      if ( typeof window === "undefined" ) self.window = self;
      this.library = import( this.BASE + "pdf.min.mjs" ).then( ( pdfjs ) => {
        pdfjs.GlobalWorkerOptions.workerSrc = new URL( this.BASE + "pdf.worker.min.mjs" , self.location.href ).href;
        return pdfjs;
      } );
    }
    return this.library;
  },

  // What PDF.js makes its extra canvases with, where there is no document.
  Canvases: class {
    create( width , height ) {
      const canvas = new OffscreenCanvas( Math.max( 1 , width ) , Math.max( 1 , height ) );
      return { canvas , context: canvas.getContext( "2d" ) };
    }

    // The page's own canvas: opaque, so its text is drawn at its crispest.
    getNoAlphaContext( canvas ) {
      return canvas.getContext( "2d" , { alpha: false } );
    }

    reset( made , width , height ) {
      made.canvas.width = Math.max( 1 , width );
      made.canvas.height = Math.max( 1 , height );
    }

    destroy( made ) {
      made.canvas.width = made.canvas.height = 0;
      made.canvas = made.context = null;
    }
  },

  // PDF.js's filters are SVG in a document; without one, none is applied.
  Filters: class {
    addFilter() { return "none"; }
    addHCMFilter() { return "none"; }
    addAlphaFilter() { return "none"; }
    addLuminosityFilter() { return "none"; }
    addKnockoutFilter() { return "none"; }
    addHighlightHCMFilter() { return "none"; }
    destroy() {}
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pageCount = LocalSplit.pageCount( qpdf , source );
    const chosen = LocalPages.parse( options.pages , pageCount );
    const pdfjs = await this.load();
    const FS = qpdf.module.FS;
    const input = FS.open( source , "r" );
    const size = LocalPages.size( qpdf , source );
    const range = new pdfjs.PDFDataRangeTransport( size , null );
    range.requestDataRange = ( begin , end ) => {
      const bytes = new Uint8Array( Math.min( end , size ) - begin );
      FS.read( input , bytes , 0 , bytes.length , begin );
      range.onDataRange( begin , bytes );
    };
    const base = new URL( this.BASE , self.location.href ).href;
    const task = pdfjs.getDocument( {
      range , disableAutoFetch: true , disableStream: true , verbosity: 0 , disableFontFace: true , useSystemFonts: false,
      CanvasFactory: this.Canvases , FilterFactory: this.Filters,
      // Said outright, since PDF.js would ask document whether it may; its
      // worker then fetches these itself, which takes whole addresses.
      useWorkerFetch: true,
      cMapUrl: base + "cmaps/" , standardFontDataUrl: base + "standard_fonts/" , wasmUrl: base + "wasm/" , iccUrl: base + "iccs/",
    } );
    const digits = String( pageCount ).length;
    try {
      const pdf = await task.promise.catch( () => { throw new Error( "damaged" ); } );
      for ( let done = 0 ; done < chosen.length ; done++ ) {
        const number = chosen[ done ] + 1;
        const page = await pdf.getPage( number );
        const viewport = page.getViewport( { scale: options.dpi / 72 } );
        if ( viewport.width * viewport.height > this.MAX_PIXELS ) throw new Error( "image_too_big" );
        const canvas = new OffscreenCanvas( Math.max( 1 , Math.ceil( viewport.width ) ) , Math.max( 1 , Math.ceil( viewport.height ) ) );
        await page.render( { canvas , viewport } ).promise;
        page.cleanup();
        const blob = await canvas.convertToBlob( options.format === "jpg" ? { type: "image/jpeg" , quality: this.JPEG_QUALITY } : { type: "image/png" } );
        const name = LocalPages.stem( sourceName ) + " - page " + String( number ).padStart( digits , "0" ) + "." + options.format;
        const target = work + "/" + ( hooks.prefix || "" ) + "page-" + number + "." + options.format;
        await qpdf.prepare( target );
        qpdf.write( target , new Uint8Array( await blob.arrayBuffer() ) );
        await hooks.output( name , target , { pages: 1 , first_page: number , last_page: number , title: "" } );
        hooks.progress( ( done + 1 ) / chosen.length , name );
      }
    } finally {
      await task.destroy().catch( () => {} );
      FS.close( input );
    }
    return { images: chosen.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalPageImages };
