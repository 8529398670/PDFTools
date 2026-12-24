// Resize pages, in the browser: app/actions/resize_pages.py.
const LocalResize = {
  DEFAULTS: { size: "a4" , margin: 0 , pages: "all" },
  SMALLEST: 9,

  moveAnnotations( pdf , ref , scale , x , y ) {
    const moved = ( values ) => LocalDrawing.numbersOf( pdf , values ).map( ( value , at ) => LocalDrawing.round( value * scale + ( at % 2 ? y : x ) ) );
    for ( const one of LocalDrawing.list( pdf , pdf.raw( ref , "/Annots" ) ) ) {
      const annot = pdf.resolve( one );
      if ( !LocalDrawing.isDict( annot ) ) continue;
      for ( const key of [ "/Rect" , "/QuadPoints" , "/Vertices" , "/L" , "/CL" ] ) {
        if ( Array.isArray( pdf.get( annot , key ) ) ) annot[ key ] = moved( annot[ key ] );
      }
      if ( Array.isArray( pdf.get( annot , "/InkList" ) ) ) annot[ "/InkList" ] = pdf.get( annot , "/InkList" ).map( moved );
      pdf.touch( annot );
    }
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const margin = options.margin * LocalDrawing.MM;
    const pdf = LocalDrawing.open( qpdf , source );
    const chosen = LocalPages.parse( options.pages , pdf.pageRefs.length );
    for ( const index of chosen ) {
      const ref = pdf.pageRefs[ index ];
      LocalDrawing.ownEverything( pdf , ref );
      const page = pdf.resolve( ref );
      const [ x0 , y0 , x1 , y1 ] = LocalDrawing.boxOf( pdf , ref );
      const [ short , tall ] = LocalDrawing.PAPER[ options.size ];
      const [ width , height ] = x1 - x0 > y1 - y0 ? [ tall , short ] : [ short , tall ];
      const room = [ width - 2 * margin , height - 2 * margin ];
      if ( Math.min( ...room ) < this.SMALLEST ) throw new Error( "margins_too_big" );
      const scale = Math.min( room[ 0 ] / ( x1 - x0 ) , room[ 1 ] / ( y1 - y0 ) );
      const x = ( width - ( x1 - x0 ) * scale ) / 2 - x0 * scale;
      const y = ( height - ( y1 - y0 ) * scale ) / 2 - y0 * scale;
      LocalDrawing.wrap( pdf , ref , "q " + scale.toFixed( 6 ) + " 0 0 " + scale.toFixed( 6 ) + " " + LocalDrawing.numbers( x , y ) + " cm "
        + LocalDrawing.numbers( x0 , y0 , x1 - x0 , y1 - y0 ) + " re W n" , "Q" );
      this.moveAnnotations( pdf , ref , scale , x , y );
      page[ "/MediaBox" ] = [ 0 , 0 , width , height ];
      for ( const key of [ "/CropBox" , "/TrimBox" , "/BleedBox" , "/ArtBox" ] ) delete page[ key ];
    }
    await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "resized" );
    return { pages: chosen.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalResize };
