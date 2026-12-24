// Split spreads, in the browser: app/actions/split_spreads.py.
const LocalSpreads = {
  DEFAULTS: { cut: "wide" , right_first: false , pages: "all" },

  halves( pdf , ref , stacked , rightFirst ) {
    const [ x0 , y0 , x1 , y1 ] = LocalDrawing.boxOf( pdf , ref );
    const turn = LocalDrawing.turnOf( pdf , ref );
    const [ middleX , middleY ] = [ ( x0 + x1 ) / 2 , ( y0 + y1 ) / 2 ];
    const [ low , high ] = Boolean( turn % 2 ) !== stacked
      ? [ [ x0 , y0 , x1 , middleY ] , [ x0 , middleY , x1 , y1 ] ]
      : [ [ x0 , y0 , middleX , y1 ] , [ middleX , y0 , x1 , y1 ] ];
    const firstIsLow = stacked ? turn === 2 || turn === 3 : turn === 0 || turn === 1;
    const pair = firstIsLow ? [ low , high ] : [ high , low ];
    if ( rightFirst && !stacked ) pair.reverse();
    return pair.map( ( box ) => box.map( LocalDrawing.round ) );
  },

  inside( pdf , annot , box ) {
    const rect = LocalDrawing.numbersOf( pdf , pdf.raw( annot , "/Rect" ) );
    if ( rect.length !== 4 || !rect.every( ( value ) => typeof value === "number" ) ) return false;
    const [ x , y ] = [ ( rect[ 0 ] + rect[ 2 ] ) / 2 , ( rect[ 1 ] + rect[ 3 ] ) / 2 ];
    return box[ 0 ] <= x && x < box[ 2 ] && box[ 1 ] <= y && y < box[ 3 ];
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pdf = LocalDrawing.open( qpdf , source );
    const chosen = new Set( LocalPages.parse( options.pages , pdf.pageRefs.length ) );
    let cut = 0;
    const refs = pdf.pageRefs.flatMap( ( ref , index ) => {
      const [ width , height ] = LocalDrawing.seenSize( pdf , ref );
      if ( !chosen.has( index ) || ( options.cut === "wide" && width <= height ) ) return [ ref ];
      LocalDrawing.ownEverything( pdf , ref );
      const page = pdf.resolve( ref );
      const boxes = this.halves( pdf , ref , options.cut === "stacked" , options.right_first );
      const other = Object.assign( {} , page );
      delete other[ "/Parent" ];
      delete other[ "/Annots" ];
      const annots = LocalDrawing.list( pdf , page[ "/Annots" ] );
      const theirs = annots.filter( ( annot ) => this.inside( pdf , annot , boxes[ 1 ] ) );
      if ( theirs.length ) {
        other[ "/Annots" ] = theirs;
        page[ "/Annots" ] = annots.filter( ( annot ) => !theirs.includes( annot ) );
      }
      [ page , other ].forEach( ( half , at ) => {
        half[ "/MediaBox" ] = boxes[ at ].slice();
        half[ "/CropBox" ] = boxes[ at ].slice();
        for ( const key of [ "/TrimBox" , "/BleedBox" , "/ArtBox" ] ) delete half[ key ];
      } );
      pdf.touch( ref );
      const second = pdf.add( other );
      theirs.forEach( ( one ) => {
        const annot = pdf.resolve( one );
        if ( !LocalDrawing.isDict( annot ) || annot[ "/P" ] === undefined ) return;
        annot[ "/P" ] = second;
        pdf.touch( annot );
      } );
      cut += 1;
      return [ ref , second ];
    } );
    if ( cut ) LocalDrawing.setPages( pdf , refs );
    return { pages: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "single pages" ) , cut };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalSpreads };
